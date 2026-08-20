from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from src.config import Settings
from src.http_client import HttpClient
from src.models import ListingCandidate
from src.parser import (
    clean_name,
    extract_from_title,
    is_listing_title,
    is_project_ticker,
    is_recent,
    looks_like_tokenized_stock,
)
from src.state import StateStore

logger = logging.getLogger(__name__)


class ExchangeCollector(ABC):
    name: str

    def __init__(self, settings: Settings, http: HttpClient, state: StateStore) -> None:
        self.settings = settings
        self.http = http
        self.state = state

    @abstractmethod
    def collect(self) -> list[ListingCandidate]:
        raise NotImplementedError

    def merge(self, items: list[ListingCandidate]) -> list[ListingCandidate]:
        merged: dict[str, ListingCandidate] = {}
        for item in items:
            if not is_project_ticker(item.ticker, self.settings.skip_tickers):
                continue
            if looks_like_tokenized_stock(item.ticker, item.name):
                continue
            item.ticker = item.ticker.upper()
            item.name = clean_name(item.name, item.ticker)
            item.exchange = self.name
            existing = merged.get(item.ticker)
            if existing is None:
                merged[item.ticker] = item
                continue
            if not existing.name and item.name:
                existing.name = item.name
            if not existing.announcement_url and item.announcement_url:
                existing.announcement_url = item.announcement_url
                existing.announcement_title = item.announcement_title
            if item.listed_at and (existing.listed_at is None or item.listed_at < existing.listed_at):
                existing.listed_at = item.listed_at
            if existing.source == "market" and item.source == "announcement":
                existing.source = "announcement"
        kept = [
            item
            for item in merged.values()
            if item.listed_at is not None and self.keep_recent(item.listed_at)
        ]
        dropped = len(merged) - len(kept)
        if dropped:
            logger.info("%s: dropped %s candidates without a recent first-pair date", self.name, dropped)
        return kept

    def from_title(
        self,
        title: str,
        url: str,
        listed_at,
        source: str = "announcement",
    ) -> list[ListingCandidate]:
        if listed_at is None or not self.keep_recent(listed_at):
            return []
        if not is_listing_title(title):
            return []
        rows: list[ListingCandidate] = []
        for ticker, name in extract_from_title(title):
            if looks_like_tokenized_stock(ticker, name):
                continue
            rows.append(
                ListingCandidate(
                    ticker=ticker,
                    exchange=self.name,
                    name=name,
                    listed_at=listed_at,
                    announcement_url=url or "",
                    announcement_title=title,
                    source=source,
                )
            )
        return rows

    @staticmethod
    def earliest_dates(rows: list[tuple[str, object]]) -> dict:
        first: dict = {}
        for ticker, listed_at in rows:
            if not ticker or listed_at is None:
                continue
            ticker = str(ticker).upper()
            current = first.get(ticker)
            if current is None or listed_at < current:
                first[ticker] = listed_at
        return first

    def apply_market_dates(self, items: list[ListingCandidate], first_listed: dict) -> list[ListingCandidate]:
        """Prefer the earliest pair date. A new quote of an old ticker is not new."""
        kept: list[ListingCandidate] = []
        for item in items:
            market_at = first_listed.get(item.ticker.upper())
            if market_at is not None:
                if item.listed_at is None or market_at < item.listed_at:
                    item.listed_at = market_at
                if not self.keep_recent(market_at):
                    logger.info(
                        "%s: skip %s, first pair is %s",
                        self.name,
                        item.ticker,
                        market_at.date() if hasattr(market_at, "date") else market_at,
                    )
                    continue
            kept.append(item)
        return kept

    def from_first_pairs(
        self,
        first_listed: dict,
        names: dict[str, str] | None = None,
    ) -> list[ListingCandidate]:
        names = names or {}
        items: list[ListingCandidate] = []
        for ticker, listed_at in first_listed.items():
            if not is_project_ticker(ticker, self.settings.skip_tickers):
                continue
            if looks_like_tokenized_stock(ticker, names.get(ticker, "")):
                continue
            if not self.keep_recent(listed_at):
                continue
            items.append(
                ListingCandidate(
                    ticker=ticker,
                    exchange=self.name,
                    name=names.get(ticker, ""),
                    listed_at=listed_at,
                    source="market",
                )
            )
        return items

    def remember_symbols(self, current_symbols: set[str]) -> None:
        self.state.replace_symbols(self.name, current_symbols)

    def snapshot_new_symbols(self, current_symbols: set[str]) -> set[str]:
        """Keep state in sync. Snapshot diffs are not a listing source."""
        self.remember_symbols(current_symbols)
        return set()

    def keep_recent(self, listed_at) -> bool:
        return is_recent(listed_at, self.settings.lookback_days)
