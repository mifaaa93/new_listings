from __future__ import annotations

import logging

from src.exchanges.base import ExchangeCollector
from src.parser import is_project_ticker, looks_like_tokenized_stock, parse_unix

logger = logging.getLogger(__name__)


class OkxCollector(ExchangeCollector):
    name = "OKX"
    announcements_url = "https://www.okx.com/api/v5/support/announcements"
    instruments_url = "https://www.okx.com/api/v5/public/instruments"

    def collect(self) -> list:
        first_listed, names, current = self._market_index()
        self.remember_symbols(current)
        items = []
        items.extend(self.apply_market_dates(self._from_announcements(), first_listed))
        items.extend(self.from_first_pairs(first_listed, names))
        return self.merge(items)

    def _from_announcements(self) -> list:
        items: list = []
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

    def _market_index(self) -> tuple[dict, dict[str, str], set[str]]:
        payload = self.http.get_json(self.instruments_url, params={"instType": "SPOT"})
        current: set[str] = set()
        date_rows: list[tuple[str, object]] = []
        names: dict[str, str] = {}
        for item in payload.get("data") or []:
            ticker = (item.get("baseCcy") or "").upper()
            if not ticker:
                continue
            if str(item.get("instCategory") or "") == "3":
                continue
            if not is_project_ticker(ticker, self.settings.skip_tickers):
                continue
            if looks_like_tokenized_stock(ticker):
                continue
            current.add(ticker)
            date_rows.append((ticker, parse_unix(item.get("listTime"))))
        return self.earliest_dates(date_rows), names, current
