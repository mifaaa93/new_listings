from __future__ import annotations

import logging

from src.exchanges.base import ExchangeCollector
from src.parser import is_project_ticker, parse_unix

logger = logging.getLogger(__name__)


class KucoinCollector(ExchangeCollector):
    name = "KuCoin"
    announcements_url = "https://api.kucoin.com/api/v3/announcements"
    symbols_url = "https://api.kucoin.com/api/v2/symbols"
    currencies_url = "https://api.kucoin.com/api/v3/currencies"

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
                params={
                    "annType": "new-listings",
                    "lang": "en_US",
                    "pageSize": 20,
                    "currentPage": page,
                },
            )
            data = payload.get("data") or {}
            rows = data.get("items") or []
            if not rows:
                break
            reached_old = False
            for row in rows:
                types = {str(item).lower() for item in (row.get("annType") or [])}
                if "futures-announcements" in types and "new-listings" in types:
                    title = row.get("annTitle") or ""
                    if "spot" not in title.lower():
                        continue
                listed_at = parse_unix(row.get("cTime"))
                if listed_at and not self.keep_recent(listed_at):
                    reached_old = True
                    continue
                items.extend(
                    self.from_title(
                        title=row.get("annTitle") or "",
                        url=row.get("annUrl") or "",
                        listed_at=listed_at,
                    )
                )
            if reached_old:
                break
        logger.info("KuCoin announcements produced %s candidates", len(items))
        return items

    def _market_index(self) -> tuple[dict, dict[str, str], set[str]]:
        payload = self.http.get_json(self.symbols_url)
        markets = payload.get("data") or []
        current: set[str] = set()
        date_rows: list[tuple[str, object]] = []
        for item in markets:
            if not item.get("enableTrading", True):
                continue
            ticker = (item.get("baseCurrency") or "").upper()
            if not is_project_ticker(ticker, self.settings.skip_tickers):
                continue
            current.add(ticker)
            date_rows.append((ticker, parse_unix(item.get("tradingStartTime"))))
        names = self._currency_names(current)
        return self.earliest_dates(date_rows), names, current

    def _currency_names(self, needed: set[str]) -> dict[str, str]:
        names: dict[str, str] = {}
        try:
            payload = self.http.get_json(self.currencies_url)
        except Exception:
            logger.exception("KuCoin currencies lookup failed")
            return names
        for item in payload.get("data") or []:
            ticker = (item.get("currency") or "").upper()
            if ticker not in needed:
                continue
            names[ticker] = (item.get("fullName") or item.get("name") or "").strip()
        return names
