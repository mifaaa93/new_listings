from __future__ import annotations

import re
from urllib.parse import urlparse

from src.models import ProjectLinks

ALLOWED_SCHEMES = {"http", "https"}

TWITTER_HOSTS = {"twitter.com", "www.twitter.com", "mobile.twitter.com", "x.com", "www.x.com"}
TELEGRAM_HOSTS = {"t.me", "www.t.me", "telegram.me", "www.telegram.me", "telegram.dog"}
DISCORD_HOSTS = {"discord.gg", "discord.com", "www.discord.com", "discordapp.com"}
LINKEDIN_HOSTS = {"linkedin.com", "www.linkedin.com"}
REDDIT_HOSTS = {"reddit.com", "www.reddit.com", "old.reddit.com"}
GITHUB_HOSTS = {"github.com", "www.github.com"}
FACEBOOK_HOSTS = {"facebook.com", "www.facebook.com", "fb.com"}
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "youtu.be"}
MEDIUM_HOSTS = {"medium.com", "www.medium.com"}

SHORTENER_HOSTS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "cutt.ly",
    "rebrand.ly",
    "rb.gy",
    "ow.ly",
    "is.gd",
    "buff.ly",
    "shorturl.at",
    "lnkd.in",
}
AGGREGATOR_HOSTS = {
    "linktr.ee",
    "linktree.com",
    "allmylinks.com",
    "beacons.ai",
    "carrd.co",
    "bio.link",
}

# Official exchange / aggregator accounts must never be stored as project socials.
DENIED_URL_PARTS = {
    "t.me/kucoin",
    "t.me/kucoin_official",
    "t.me/kucoin_news",
    "t.me/mexcenglish",
    "t.me/mexc_official",
    "t.me/gateio_en",
    "t.me/gateio",
    "t.me/gate_io",
    "t.me/okxofficial_en",
    "t.me/okxofficial",
    "t.me/coingecko",
    "t.me/coinmarketcap",
    "x.com/kucoin",
    "twitter.com/kucoin",
    "x.com/mexc_official",
    "twitter.com/mexc_official",
    "x.com/gate_io",
    "twitter.com/gate_io",
    "x.com/okx",
    "twitter.com/okx",
    "x.com/coingecko",
    "twitter.com/coingecko",
    "x.com/coinmarketcap",
    "discord.gg/kucoin",
    "discord.gg/mexc",
    "discord.gg/gateio",
    "discord.com/invite/okx",
    "linkedin.com/company/kucoin",
    "linkedin.com/company/mexc",
    "linkedin.com/company/gate-io",
    "linkedin.com/company/gate.io",
    "linkedin.com/company/okx",
    "linkedin.com/company/okex",
    "linkedin.com/company/coingecko",
    "linkedin.com/company/coinmarketcap",
    "linkedin.com/company/binance",
}

EXCHANGE_WEBSITE_HOSTS = {
    "www.kucoin.com",
    "kucoin.com",
    "www.mexc.com",
    "mexc.com",
    "www.gate.io",
    "gate.io",
    "www.gate.com",
    "gate.com",
    "www.okx.com",
    "okx.com",
    "www.coingecko.com",
    "coingecko.com",
    "www.coinmarketcap.com",
    "coinmarketcap.com",
}

SOCIAL_HOSTS = (
    TWITTER_HOSTS
    | TELEGRAM_HOSTS
    | DISCORD_HOSTS
    | LINKEDIN_HOSTS
    | REDDIT_HOSTS
    | GITHUB_HOSTS
    | FACEBOOK_HOSTS
    | YOUTUBE_HOSTS
    | MEDIUM_HOSTS
)


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def normalize_url(url: str | None) -> str:
    if not url:
        return ""
    url = str(url).strip()
    if not url or url in {"http://", "https://", "None", "null"}:
        return ""
    if url.startswith("www."):
        url = "https://" + url
    if url.startswith("//"):
        url = "https:" + url
    if not re.match(r"^https?://", url, re.I):
        if url.startswith("t.me/") or url.startswith("discord.gg/"):
            url = "https://" + url
        else:
            return ""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        return ""
    if not parsed.netloc:
        return ""
    cleaned = parsed._replace(fragment="").geturl()
    return cleaned.rstrip("/")


def _denied(url: str) -> bool:
    lowered = url.lower()
    host = _host(url)
    if host in SHORTENER_HOSTS or host in AGGREGATOR_HOSTS:
        return True
    return any(part in lowered for part in DENIED_URL_PARTS)


def classify_url(url: str | None) -> tuple[str, str]:
    """Return (kind, normalized_url) or ('', '') if the link is not trusted."""
    url = normalize_url(url)
    if not url or _denied(url):
        return "", ""
    host = _host(url)
    if host in TWITTER_HOSTS:
        return "twitter", url
    if host in TELEGRAM_HOSTS:
        return "telegram", url
    if host in DISCORD_HOSTS:
        return "discord", url
    if host in LINKEDIN_HOSTS:
        return "linkedin", url
    if host in REDDIT_HOSTS:
        return "reddit", url
    if host in GITHUB_HOSTS:
        return "github", url
    if host in FACEBOOK_HOSTS:
        return "facebook", url
    if host in YOUTUBE_HOSTS:
        return "youtube", url
    if host in MEDIUM_HOSTS:
        return "medium", url
    if host in EXCHANGE_WEBSITE_HOSTS:
        return "", ""
    if host:
        return "website", url
    return "", ""


def twitter_from_handle(handle: str | None) -> str:
    handle = (handle or "").strip().lstrip("@")
    if not handle or "/" in handle or " " in handle:
        return ""
    kind, url = classify_url(f"https://x.com/{handle}")
    return url if kind == "twitter" else ""


def telegram_from_handle(handle: str | None) -> str:
    handle = (handle or "").strip().lstrip("@")
    if not handle or "/" in handle or " " in handle:
        return ""
    kind, url = classify_url(f"https://t.me/{handle}")
    return url if kind == "telegram" else ""


def apply_classified(links: ProjectLinks, url: str | None) -> None:
    kind, clean = classify_url(url)
    if not kind or not clean:
        return
    if kind == "website" and not links.website:
        links.website = clean
    elif kind == "twitter" and not links.twitter_x_url:
        links.twitter_x_url = clean
    elif kind == "telegram" and not links.telegram_url:
        links.telegram_url = clean
    elif kind == "linkedin" and not links.linkedin_url:
        links.linkedin_url = clean
    elif kind == "discord" and not links.discord_url:
        links.discord_url = clean
    elif kind in {"reddit", "github", "facebook", "youtube", "medium"}:
        if clean not in links.other_social_links:
            links.other_social_links.append(clean)


def first_http(values: list | tuple | str | None) -> str:
    if isinstance(values, str):
        return values
    if not values:
        return ""
    for item in values:
        if item:
            return str(item)
    return ""
