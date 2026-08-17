from __future__ import annotations

import logging
import time

from src.config import Settings
from src.http_client import HttpClient
from src.links import apply_classified, first_http
from src.models import ListingCandidate, ProjectLinks
from src.parser import ticker_variants

logger = logging.getLogger(__name__)


class CoinMarketCapEnricher:
    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http
        self.base = "https://pro-api.coinmarketcap.com"

    def enrich(self, candidate: ListingCandidate) -> ProjectLinks:
        links = ProjectLinks()
        if not self.settings.coinmarketcap_api_key:
            return links
        coin = None
        for symbol in ticker_variants(candidate.ticker):
            time.sleep(0.5)
            try:
                payload = self.http.get_json(
                    f"{self.base}/v2/cryptocurrency/info",
                    params={"symbol": symbol},
                    headers={"X-CMC_PRO_API_KEY": self.settings.coinmarketcap_api_key},
                )
            except Exception as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status in {400, 404}:
                    continue
                logger.exception("CoinMarketCap lookup failed for %s", symbol)
                continue
            data = (payload.get("data") or {}).get(symbol.upper()) or []
            if isinstance(data, dict):
                data = [data]
            coin = self._pick(data, candidate)
            if coin:
                break
        if not coin:
            logger.info("CoinMarketCap has no match for %s", candidate.ticker)
            return links

        slug = coin.get("slug")
        if slug:
            links.coinmarketcap_url = f"https://coinmarketcap.com/currencies/{slug}/"
        links.token_name = (coin.get("name") or "").strip()
        urls = coin.get("urls") or {}
        apply_classified(links, first_http(urls.get("website")))
        for key in ("twitter", "telegram", "chat", "message_board", "reddit", "source_code", "facebook"):
            for url in urls.get(key) or []:
                apply_classified(links, url)
        return links

    @staticmethod
    def _pick(coins: list[dict], candidate: ListingCandidate) -> dict | None:
        if not coins:
            return None
        name = (candidate.name or "").strip().lower()
        if name:
            named = [
                coin
                for coin in coins
                if name in str(coin.get("name") or "").lower()
                or str(coin.get("name") or "").lower() in name
            ]
            if named:
                return named[0]
        return coins[0]
