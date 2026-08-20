from __future__ import annotations

import logging

from src.exchanges.base import ExchangeCollector
from src.parser import is_project_ticker, is_stock_category, parse_unix

logger = logging.getLogger(__name__)


class GateCollector(ExchangeCollector):
    name = "Gate"
    pairs_url = "https://api.gateio.ws/api/v4/spot/currency_pairs"
    currencies_url = "https://api.gateio.ws/api/v4/spot/currencies"

    def collect(self) -> list:
        stocks = self._stock_tickers()
        pairs = self.http.get_json(self.pairs_url)
        current: set[str] = set()
        names: dict[str, str] = {}
        date_rows: list[tuple[str, object]] = []

        for item in pairs:
            if item.get("trade_status") not in {None, "", "tradable", "buyable", "sellable"}:
                continue
            ticker = (item.get("base") or "").upper()
            if not is_project_ticker(ticker, self.settings.skip_tickers):
                continue
            if ticker in stocks:
                continue
            current.add(ticker)
            base_name = (item.get("base_name") or "").strip()
            if base_name:
                names[ticker] = base_name
            date_rows.append((ticker, parse_unix(item.get("buy_start"))))

        first_listed = self.earliest_dates(date_rows)
        self.remember_symbols(current)
        items = self.from_first_pairs(first_listed, names)
        logger.info("Gate produced %s first-pair candidates", len(items))
        return self.merge(items)

    def _stock_tickers(self) -> set[str]:
        try:
            rows = self.http.get_json(self.currencies_url)
        except Exception:
            logger.exception("Gate currencies lookup failed")
            return set()
        stocks: set[str] = set()
        for item in rows or []:
            if not is_stock_category(item.get("category")):
                continue
            ticker = (item.get("currency") or "").upper()
            if ticker:
                stocks.add(ticker)
        if stocks:
            logger.info("Gate skipped %s stock/tokenized tickers", len(stocks))
        return stocks
