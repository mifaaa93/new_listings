from __future__ import annotations

import logging

from src.exchanges.base import ExchangeCollector
from src.parser import is_project_ticker, parse_unix

logger = logging.getLogger(__name__)


class MexcCollector(ExchangeCollector):
    name = "MEXC"
    announcements_url = "https://api.mexc.com/api/v3/announcements"
    exchange_info_url = "https://api.mexc.com/api/v3/exchangeInfo"

    def collect(self) -> list:
        first_listed, names, current = self._market_index()
        self.remember_symbols(current)
        items = []
        items.extend(self.apply_market_dates(self._from_announcements(), first_listed))
        items.extend(self.from_first_pairs(first_listed, names))
        return self.merge(items)

    def _from_announcements(self) -> list:
        items: list = []
        for page in range(1, 6):
            payload = self.http.get_json(
                self.announcements_url,
                params={"language": "en-US", "page": page, "limit": 20},
            )
            rows = self._announcement_rows(payload)
            if not rows:
                break
            reached_old = False
            for row in rows:
                listed_at = parse_unix(row.get("postTime"))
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
        logger.info("MEXC announcements produced %s candidates", len(items))
        return items

    def _announcement_rows(self, payload: dict) -> list[dict]:
        data = payload.get("data")
        if isinstance(data, list) and data:
            first = data[0]
            if isinstance(first, dict) and "details" in first:
                return first.get("details") or []
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict):
            return data.get("details") or []
        return []

    def _market_index(self) -> tuple[dict, dict[str, str], set[str]]:
        payload = self.http.get_json(self.exchange_info_url)
        names: dict[str, str] = {}
        current: set[str] = set()
        date_rows: list[tuple[str, object]] = []
        for item in payload.get("symbols") or []:
            if not item.get("isSpotTradingAllowed"):
                continue
            ticker = (item.get("baseAsset") or "").upper()
            if not is_project_ticker(ticker, self.settings.skip_tickers):
                continue
            current.add(ticker)
            full_name = (item.get("fullName") or "").strip()
            if full_name:
                names[ticker] = full_name
            date_rows.append((ticker, parse_unix(item.get("firstOpenTime"))))
        return self.earliest_dates(date_rows), names, current
