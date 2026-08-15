from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from src.config import Settings
from src.http_client import HttpClient
from src.models import ListingCandidate
from src.parser import clean_name, extract_from_title, is_listing_title, is_project_ticker, is_recent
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
            if existing.listed_at is None and item.listed_at is not None:
                existing.listed_at = item.listed_at
            if existing.source == "market" and item.source == "announcement":
                existing.source = "announcement"
        return list(merged.values())

    def from_title(
        self,
        title: str,
        url: str,
        listed_at,
        source: str = "announcement",
    ) -> list[ListingCandidate]:
        if not is_listing_title(title):
            return []
        rows: list[ListingCandidate] = []
        for ticker, name in extract_from_title(title):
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

    def snapshot_new_symbols(self, current_symbols: set[str]) -> set[str]:
        known = self.state.known_symbols(self.name)
        self.state.replace_symbols(self.name, current_symbols)
        if not known:
            logger.info("%s: first snapshot stored %s symbols", self.name, len(current_symbols))
            return set()
        return {symbol for symbol in current_symbols if symbol not in known}

    def keep_recent(self, listed_at) -> bool:
        return is_recent(listed_at, self.settings.lookback_days)
