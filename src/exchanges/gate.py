from __future__ import annotations

import logging

from src.exchanges.base import ExchangeCollector
from src.models import ListingCandidate
from src.parser import is_project_ticker, parse_unix

logger = logging.getLogger(__name__)


class GateCollector(ExchangeCollector):
    name = "Gate"
    pairs_url = "https://api.gateio.ws/api/v4/spot/currency_pairs"

    def collect(self) -> list[ListingCandidate]:
        pairs = self.http.get_json(self.pairs_url)
        current: set[str] = set()
        recent: list[ListingCandidate] = []
        names: dict[str, str] = {}

        for item in pairs:
            if item.get("trade_status") not in {None, "", "tradable", "buyable", "sellable"}:
                continue
            ticker = (item.get("base") or "").upper()
            if not is_project_ticker(ticker, self.settings.skip_tickers):
                continue
            current.add(ticker)
            base_name = (item.get("base_name") or "").strip()
            if base_name:
                names[ticker] = base_name
            listed_at = parse_unix(item.get("buy_start"))
            if listed_at and self.keep_recent(listed_at):
                recent.append(
                    ListingCandidate(
                        ticker=ticker,
                        exchange=self.name,
                        name=base_name,
                        listed_at=listed_at,
                        source="market",
                    )
                )

        snapshot_new = self.snapshot_new_symbols(current)
        for ticker in snapshot_new:
            if any(item.ticker == ticker for item in recent):
                continue
            recent.append(
                ListingCandidate(
                    ticker=ticker,
                    exchange=self.name,
                    name=names.get(ticker, ""),
                    source="market",
                )
            )

        logger.info("Gate produced %s recent/new candidates", len(recent))
        return self.merge(recent)
