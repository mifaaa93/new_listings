from __future__ import annotations

import logging

from src.exchanges.base import ExchangeCollector
from src.models import ListingCandidate
from src.parser import is_project_ticker, parse_unix

logger = logging.getLogger(__name__)


class KucoinCollector(ExchangeCollector):
    name = "KuCoin"
    announcements_url = "https://api.kucoin.com/api/v3/announcements"
    symbols_url = "https://api.kucoin.com/api/v2/symbols"
    currencies_url = "https://api.kucoin.com/api/v3/currencies"

    def collect(self) -> list[ListingCandidate]:
        items: list[ListingCandidate] = []
        items.extend(self._from_announcements())
        items.extend(self._from_snapshot())
        return self.merge(items)

    def _from_announcements(self) -> list[ListingCandidate]:
        items: list[ListingCandidate] = []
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

    def _from_snapshot(self) -> list[ListingCandidate]:
        payload = self.http.get_json(self.symbols_url)
        markets = payload.get("data") or []
        current: set[str] = set()
        for item in markets:
            if not item.get("enableTrading", True):
                continue
            ticker = (item.get("baseCurrency") or "").upper()
            if is_project_ticker(ticker, self.settings.skip_tickers):
                current.add(ticker)

        names = self._currency_names(current)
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
        logger.info("KuCoin snapshot found %s new symbols", len(items))
        return items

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
