from __future__ import annotations

import logging
import time

from src.config import Settings
from src.http_client import HttpClient
from src.links import apply_classified, first_http, telegram_from_handle, twitter_from_handle
from src.models import ListingCandidate, ProjectLinks
from src.parser import ticker_variants

logger = logging.getLogger(__name__)


class CoinGeckoEnricher:
    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http
        plan = settings.coingecko_api_plan
        if plan == "pro":
            self.base = "https://pro-api.coingecko.com/api/v3"
            self.header_name = "x-cg-pro-api-key"
        else:
            self.base = "https://api.coingecko.com/api/v3"
            self.header_name = "x-cg-demo-api-key"
        self._pause = 2.2 if plan != "pro" else 0.4

    def _headers(self) -> dict[str, str]:
        if not self.settings.coingecko_api_key:
            return {}
        return {self.header_name: self.settings.coingecko_api_key}

    def enrich(self, candidate: ListingCandidate) -> ProjectLinks:
        links = ProjectLinks()
        coin = self._search(candidate)
        if not coin:
            return links
        coin_id = coin.get("id")
        if not coin_id:
            return links
        links.coingecko_url = f"https://www.coingecko.com/en/coins/{coin_id}"
        links.token_name = (coin.get("name") or "").strip()
        details = self._details(coin_id)
        if not details:
            return links
        if details.get("name"):
            links.token_name = details["name"].strip()
        raw_links = details.get("links") or {}
        apply_classified(links, first_http(raw_links.get("homepage")))
        apply_classified(links, twitter_from_handle(raw_links.get("twitter_screen_name")))
        apply_classified(links, telegram_from_handle(raw_links.get("telegram_channel_identifier")))
        for url in raw_links.get("chat_url") or []:
            apply_classified(links, url)
        apply_classified(links, raw_links.get("subreddit_url"))
        for url in (raw_links.get("repos_url") or {}).get("github") or []:
            apply_classified(links, url)
        return links

    def _search(self, candidate: ListingCandidate) -> dict | None:
        queries = []
        for item in (candidate.ticker, *ticker_variants(candidate.ticker), candidate.name):
            text = (item or "").strip()
            if text and text.lower() not in {q.lower() for q in queries}:
                queries.append(text)
        for query in queries:
            time.sleep(self._pause)
            try:
                payload = self.http.get_json(
                    f"{self.base}/search",
                    params={"query": query},
                    headers=self._headers(),
                )
            except Exception:
                logger.exception("CoinGecko search failed for %s", query)
                continue
            picked = self._pick(payload.get("coins") or [], candidate)
            if picked:
                return picked
        return None

    def _details(self, coin_id: str) -> dict | None:
        time.sleep(self._pause)
        try:
            return self.http.get_json(
                f"{self.base}/coins/{coin_id}",
                params={
                    "localization": "false",
                    "tickers": "false",
                    "market_data": "false",
                    "community_data": "false",
                    "developer_data": "false",
                    "sparkline": "false",
                },
                headers=self._headers(),
            )
        except Exception:
            logger.exception("CoinGecko details failed for %s", coin_id)
            return None

    @staticmethod
    def _pick(coins: list[dict], candidate: ListingCandidate) -> dict | None:
        symbols = {item.lower() for item in ticker_variants(candidate.ticker)}
        exact = [coin for coin in coins if str(coin.get("symbol") or "").lower() in symbols]
        name = (candidate.name or "").strip().lower()
        named = []
        if name:
            named = [
                coin
                for coin in coins
                if name in str(coin.get("name") or "").lower()
                or str(coin.get("name") or "").lower() in name
            ]
        pool = exact or named
        if not pool:
            return None
        return min(pool, key=lambda coin: coin.get("market_cap_rank") or 10_000_000)
