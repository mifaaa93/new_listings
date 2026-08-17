from __future__ import annotations

import logging
import re

from src.exchanges.base import ExchangeCollector
from src.models import ListingCandidate
from src.parser import is_project_ticker, parse_unix

logger = logging.getLogger(__name__)

SKIP_TITLE_RE = re.compile(
    r"futures|perpetual|\bperp\b|bstocks|tokenized securities|tradfi|"
    r"hodler airdrops|trading bots|stock trading|collateral|"
    r"earn, buy crypto|margin & futures|delist",
    re.I,
)


class BinanceCollector(ExchangeCollector):
    name = "Binance"
    announcements_url = "https://www.binance.com/bapi/composite/v1/public/cms/article/list/query"
    exchange_info_url = "https://api.binance.com/api/v3/exchangeInfo"
    catalog_id = 48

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
                params={
                    "type": 1,
                    "catalogId": self.catalog_id,
                    "pageNo": page,
                    "pageSize": 20,
                },
            )
            catalogs = (payload.get("data") or {}).get("catalogs") or []
            articles = catalogs[0].get("articles") if catalogs else []
            if not articles:
                break
            reached_old = False
            for row in articles:
                title = row.get("title") or ""
                if SKIP_TITLE_RE.search(title):
                    continue
                listed_at = parse_unix(row.get("releaseDate"))
                if listed_at and not self.keep_recent(listed_at):
                    reached_old = True
                    continue
                code = row.get("code") or ""
                url = (
                    f"https://www.binance.com/en/support/announcement/{code}"
                    if code
                    else ""
                )
                items.extend(self.from_title(title=title, url=url, listed_at=listed_at))
            if reached_old:
                break
        logger.info("Binance announcements produced %s candidates", len(items))
        return items

    def _from_snapshot(self) -> list[ListingCandidate]:
        payload = self.http.get_json(self.exchange_info_url)
        current: set[str] = set()
        for item in payload.get("symbols") or []:
            if item.get("status") != "TRADING":
                continue
            permissions = item.get("permissions") or []
            if permissions and "SPOT" not in permissions:
                continue
            ticker = (item.get("baseAsset") or "").upper()
            if is_project_ticker(ticker, self.settings.skip_tickers):
                current.add(ticker)

        new_symbols = self.snapshot_new_symbols(current)
        items = [
            ListingCandidate(ticker=ticker, exchange=self.name, source="market")
            for ticker in sorted(new_symbols)
        ]
        logger.info("Binance snapshot found %s new symbols", len(items))
        return items
