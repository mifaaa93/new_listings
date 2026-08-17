from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


EXCHANGE_LABELS = {
    "mexc": "MEXC",
    "kucoin": "KuCoin",
    "gate": "Gate",
    "okx": "OKX",
    "binance": "Binance",
}
EXCHANGE_ORDER = ["MEXC", "KuCoin", "Gate", "OKX", "Binance"]


def parse_exchanges(value: str | None) -> list[str]:
    if not value:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for part in str(value).replace("|", ",").split(","):
        raw = part.strip()
        if not raw:
            continue
        label = EXCHANGE_LABELS.get(raw.lower(), raw)
        key = label.lower()
        if key in seen:
            continue
        seen.add(key)
        found.append(label)
    return found


def format_exchanges(exchanges: list[str] | tuple[str, ...] | set[str]) -> str:
    found = parse_exchanges(",".join(exchanges))
    found.sort(
        key=lambda name: EXCHANGE_ORDER.index(name) if name in EXCHANGE_ORDER else 99
    )
    return ", ".join(found)


SHEET_HEADERS = [
    "token_name",
    "ticker",
    "exchange",
    "coinmarketcap_url",
    "coingecko_url",
    "website",
    "telegram_url",
    "twitter_x_url",
    "linkedin_url",
    "discord_url",
    "other_social_links",
    "announcement_url",
    "listed_at",
    "collected_at",
    "source",
    "tg_processed",
]

ADMIN_SHEET_HEADERS = [
    "contact_username",
    "token_name",
    "project_name",
    "telegram_group_link",
    "contact_role",
    "custom_role",
    "contact_display_name",
]

TG_STATUS_NO = "no"
TG_STATUS_YES = "yes"
TG_STATUS_SKIP = "skip"
TG_STATUS_ERROR = "error"
TG_PENDING_STATUSES = {"", TG_STATUS_NO, TG_STATUS_ERROR, "нет", "не обработано", "ошибка"}
TG_DONE_STATUSES = {TG_STATUS_YES, TG_STATUS_SKIP, "да", "обработано", "пропуск"}


@dataclass(slots=True)
class ListingCandidate:
    ticker: str
    exchange: str
    name: str = ""
    listed_at: datetime | None = None
    announcement_url: str = ""
    announcement_title: str = ""
    source: str = "announcement"
    exchanges: list[str] = field(default_factory=list)

    @property
    def dedupe_key(self) -> str:
        return self.ticker.upper()

    @property
    def exchange_label(self) -> str:
        return format_exchanges(self.exchanges or [self.exchange])


@dataclass(slots=True)
class ProjectLinks:
    website: str = ""
    telegram_url: str = ""
    twitter_x_url: str = ""
    linkedin_url: str = ""
    discord_url: str = ""
    other_social_links: list[str] = field(default_factory=list)
    coingecko_url: str = ""
    coinmarketcap_url: str = ""
    token_name: str = ""

    def merge_from(self, other: "ProjectLinks") -> None:
        """Fill empty fields from another source. Never overwrite a trusted value."""
        for field_name in (
            "website",
            "telegram_url",
            "twitter_x_url",
            "linkedin_url",
            "discord_url",
            "coingecko_url",
            "coinmarketcap_url",
            "token_name",
        ):
            if not getattr(self, field_name) and getattr(other, field_name):
                setattr(self, field_name, getattr(other, field_name))
        existing = set(self.other_social_links)
        for url in other.other_social_links:
            if url not in existing:
                self.other_social_links.append(url)
                existing.add(url)


@dataclass(slots=True)
class ListingRow:
    token_name: str
    ticker: str
    exchange: str
    coinmarketcap_url: str = ""
    coingecko_url: str = ""
    website: str = ""
    telegram_url: str = ""
    twitter_x_url: str = ""
    linkedin_url: str = ""
    discord_url: str = ""
    other_social_links: str = ""
    announcement_url: str = ""
    listed_at: float | str = ""
    collected_at: float | str = ""
    source: str = ""
    tg_processed: str = TG_STATUS_NO

    def as_sheet_row(self) -> list[str | float]:
        return [getattr(self, name) for name in SHEET_HEADERS]
