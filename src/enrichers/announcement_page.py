from __future__ import annotations

import logging
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from src.http_client import HttpClient
from src.links import apply_classified
from src.models import ProjectLinks

logger = logging.getLogger(__name__)

TRUSTED_ANNOUNCEMENT_HOSTS = {
    "www.kucoin.com",
    "kucoin.com",
    "www.mexc.com",
    "mexc.com",
    "www.okx.com",
    "okx.com",
    "www.gate.com",
    "gate.com",
    "www.gate.io",
    "gate.io",
}

LABEL_HINTS = (
    "website",
    "official",
    "twitter",
    "telegram",
    "discord",
    "linkedin",
    "project",
    "homepage",
    "x.com",
)


class AnnouncementPageEnricher:
    def __init__(self, http: HttpClient) -> None:
        self.http = http

    def enrich(self, announcement_url: str) -> ProjectLinks:
        links = ProjectLinks()
        if not announcement_url:
            return links
        host = (urlparse(announcement_url).hostname or "").lower()
        if host not in TRUSTED_ANNOUNCEMENT_HOSTS:
            return links
        try:
            html = self.http.get_text(announcement_url)
        except Exception:
            logger.warning("Could not fetch announcement page %s", announcement_url)
            return links

        soup = BeautifulSoup(html, "lxml")
        for anchor in soup.find_all("a", href=True):
            href = anchor.get("href") or ""
            context = " ".join(
                part
                for part in (
                    anchor.get_text(" ", strip=True),
                    (anchor.parent.get_text(" ", strip=True) if anchor.parent else ""),
                )
                if part
            ).lower()
            if not any(hint in context for hint in LABEL_HINTS):
                # Still accept obvious social destinations from official pages.
                lowered = href.lower()
                if not any(token in lowered for token in ("t.me/", "twitter.com/", "x.com/", "discord.", "linkedin.com/")):
                    continue
            apply_classified(links, href)
        return links
