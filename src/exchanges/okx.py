from __future__ import annotations

import logging

from src.exchanges.base import ExchangeCollector
from src.models import ListingCandidate
from src.parser import is_project_ticker, looks_like_tokenized_stock, parse_unix

logger = logging.getLogger(__name__)


class OkxCollector(ExchangeCollector):
    name = "OKX"
    announcements_url = "https://www.okx.com/api/v5/support/announcements"
    instruments_url = "https://www.okx.com/api/v5/public/instruments"

    def collect(self) -> list[ListingCandidate]:
        items: list[ListingCandidate] = []
        items.extend(self._from_announcements())
        items.extend(self._from_instruments())
        return self.merge(items)

    def _from_announcements(self) -> list[ListingCandidate]:
        items: list[ListingCandidate] = []
        for page in range(1, 4):
            payload = self.http.get_json(
                self.announcements_url,
                params={"annType": "announcements-new-listings", "page": str(page)},
                headers={"Accept-Language": "en-US"},
            )
            data = payload.get("data") or []
            details = []
            if data and isinstance(data[0], dict):
                details = data[0].get("details") or []
            if not details:
                break
            reached_old = False
            for row in details:
                listed_at = parse_unix(row.get("pTime") or row.get("businessPTime"))
                if listed_at and not self.keep_recent(listed_at):
                    reached_old = True
                    continue
                items.extend(
                    self.from_title(
                        title=row.get("title") or "",
                        url=row.get("url") or "",
                        listed_at=listed_at,
                    )
                )
            if reached_old:
                break
        logger.info("OKX announcements produced %s candidates", len(items))
        return items

    def _from_instruments(self) -> list[ListingCandidate]:
        payload = self.http.get_json(self.instruments_url, params={"instType": "SPOT"})
        instruments = payload.get("data") or []
        current: set[str] = set()
        recent: list[ListingCandidate] = []
        for item in instruments:
            ticker = (item.get("baseCcy") or "").upper()
            if not is_project_ticker(ticker, self.settings.skip_tickers):
                continue
            current.add(ticker)
            listed_at = parse_unix(item.get("listTime"))
            if listed_at and self.keep_recent(listed_at) and not looks_like_tokenized_stock(ticker):
                recent.append(
                    ListingCandidate(
                        ticker=ticker,
                        exchange=self.name,
                        listed_at=listed_at,
                        source="market",
                    )
                )

        snapshot_new = self.snapshot_new_symbols(current)
        for ticker in snapshot_new:
            if looks_like_tokenized_stock(ticker):
                continue
            if any(item.ticker == ticker for item in recent):
                continue
            recent.append(
                ListingCandidate(
                    ticker=ticker,
                    exchange=self.name,
                    source="market",
                )
            )
        logger.info("OKX instruments produced %s recent/new candidates", len(recent))
        return recent
