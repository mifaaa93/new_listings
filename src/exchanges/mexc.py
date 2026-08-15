from __future__ import annotations

import logging

from src.exchanges.base import ExchangeCollector
from src.models import ListingCandidate
from src.parser import is_project_ticker, parse_unix

logger = logging.getLogger(__name__)


class MexcCollector(ExchangeCollector):
    name = "MEXC"
    announcements_url = "https://api.mexc.com/api/v3/announcements"
    exchange_info_url = "https://api.mexc.com/api/v3/exchangeInfo"

    def collect(self) -> list[ListingCandidate]:
        items: list[ListingCandidate] = []
        items.extend(self._from_announcements())
        items.extend(self._from_snapshot())
        return self.merge(items)

    def _from_announcements(self) -> list[ListingCandidate]:
        items: list[ListingCandidate] = []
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

    def _from_snapshot(self) -> list[ListingCandidate]:
        payload = self.http.get_json(self.exchange_info_url)
        symbols = payload.get("symbols") or []
        names: dict[str, str] = {}
        current: set[str] = set()
        for item in symbols:
            if not item.get("isSpotTradingAllowed"):
                continue
            ticker = (item.get("baseAsset") or "").upper()
            if not is_project_ticker(ticker, self.settings.skip_tickers):
                continue
            current.add(ticker)
            full_name = (item.get("fullName") or "").strip()
            if full_name:
                names[ticker] = full_name

        new_symbols = self.snapshot_new_symbols(current)
        items = [
            ListingCandidate(
                ticker=ticker,
                exchange=self.name,
                name=names.get(ticker, ""),
                source="market",
            )
            for ticker in sorted(new_symbols)
        ]
        logger.info("MEXC snapshot found %s new symbols", len(items))
        return items
