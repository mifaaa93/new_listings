from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

QUOTE_ASSETS = {
    "USDT",
    "USDC",
    "USD",
    "BTC",
    "ETH",
    "EUR",
    "FDUSD",
    "TUSD",
    "DAI",
    "BUSD",
    "USDE",
    "USD1",
}

LEVERAGE_TICKER_RE = re.compile(r".+\d+[LS]$", re.I)
LEVERAGE_NAME_RE = re.compile(r"\d+x\s*(long|short)|leveraged", re.I)

# Spot listing language. Futures / stocks / perps are excluded separately.
LISTING_HINT_RE = re.compile(
    r"\b(list|lists|listing|listed|will list|to list|gets listed|"
    r"world premiere|initial listing|now available|now live|innovation zone)\b",
    re.I,
)
SKIP_TITLE_RE = re.compile(
    r"futures|perpetual|\bperp\b|x-perp|stock futures|tokenized stock|"
    r"tokenized|tokenised|tradfi|bstocks|gstocks|equity x-perp|"
    r"delist|dividend|funding rate|copy trade|spot grid|"
    r"leveraged token|index perpetual|maintenance|"
    r"cash dividend|contract swap|coming soon|pre-market|"
    r"deposits and withdrawals",
    re.I,
)
STOCK_NAME_RE = re.compile(
    r"\b(inc\.?|incorporated|corp\.?|corporation|holdings?|"
    r"tokenized|tokenised|\betf\b|ordinary shares?)\b",
    re.I,
)
STOCK_CATEGORIES = {"gstocks", "stocks", "bstocks", "tokenized-stock", "tokenized_stock"}

NAME_TICKER_RE = re.compile(
    r"([A-Za-z0-9][A-Za-z0-9 .&+]{0,48}?)\s*\(([A-Z0-9]{2,15})\)"
)
PAIR_WITH_NAME_RE = re.compile(
    r"\b([A-Z0-9]{2,15})[-_/](?:USDT|USDC|USD|BTC|ETH)\s*\(([A-Za-z0-9][A-Za-z0-9 .&+]{0,48})\)"
)
PAIR_RE = re.compile(r"\b([A-Z0-9]{2,15})[-_/](USDT|USDC|USD|BTC|ETH)\b")
BARE_TICKER_RE = re.compile(
    r"(?:list|lists|listing|listed)\s+([A-Z][A-Z0-9]{1,14})\b",
    re.I,
)


# Google Sheets / Excel serial day 0 is 1899-12-30.
_SHEETS_EPOCH = datetime(1899, 12, 30)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_sheets_datetime(value: datetime | None, tz: ZoneInfo | None = None) -> float | str:
    """Number serial that Google Sheets stores as a real date/time."""
    if value is None:
        return ""
    target = tz or timezone.utc
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    local = value.astimezone(target).replace(microsecond=0, tzinfo=None)
    return (local - _SHEETS_EPOCH).total_seconds() / 86400.0


def from_sheets_datetime(serial: float, tz: ZoneInfo | None = None) -> datetime:
    naive = _SHEETS_EPOCH + timedelta(days=float(serial))
    return naive.replace(tzinfo=tz or timezone.utc)


def parse_unix(value: int | float | str | None) -> datetime | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number > 10_000_000_000:
        number /= 1000
    return datetime.fromtimestamp(number, tz=timezone.utc)


def lookback_cutoff(days: int) -> datetime:
    return utcnow() - timedelta(days=days)


def is_recent(ts: datetime | None, days: int) -> bool:
    if ts is None:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts >= lookback_cutoff(days)


def normalize_ticker(ticker: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", ticker.upper())


def ticker_variants(ticker: str) -> list[str]:
    """Gate stock tokens often add a trailing G (ZHIPUG → ZHIPU)."""
    ticker = normalize_ticker(ticker)
    variants = [ticker]
    if len(ticker) > 3 and ticker.endswith("G") and not ticker.endswith(("3L", "3S", "5L", "5S")):
        variants.append(ticker[:-1])
    return variants


def is_project_ticker(ticker: str, skip_tickers: set[str] | None = None) -> bool:
    ticker = normalize_ticker(ticker)
    if len(ticker) < 2 or len(ticker) > 15:
        return False
    if ticker in QUOTE_ASSETS:
        return False
    if skip_tickers and ticker in skip_tickers:
        return False
    if LEVERAGE_TICKER_RE.match(ticker):
        return False
    return True


TOKENIZED_STOCK_RE = re.compile(r"^X[A-Z]{2,10}$")
KNOWN_X_TICKERS = {
    "XAI",
    "XAUT",
    "XCH",
    "XCN",
    "XDC",
    "XEC",
    "XEM",
    "XEN",
    "XLM",
    "XMR",
    "XNO",
    "XRP",
    "XTZ",
    "XUSD",
    "XYM",
    "XYO",
}


def looks_like_tokenized_stock(ticker: str, name: str = "") -> bool:
    ticker = normalize_ticker(ticker)
    if ticker in KNOWN_X_TICKERS:
        return False
    if TOKENIZED_STOCK_RE.match(ticker):
        return True
    return bool(name and STOCK_NAME_RE.search(name))


def is_stock_category(values) -> bool:
    if not values:
        return False
    if isinstance(values, str):
        values = [values]
    return bool({str(item).strip().lower() for item in values} & STOCK_CATEGORIES)


def is_listing_title(title: str) -> bool:
    if not title:
        return False
    if SKIP_TITLE_RE.search(title):
        return False
    return bool(LISTING_HINT_RE.search(title))


NAME_PREFIX_RE = re.compile(
    r"^.*\b(?:to list|will list|list|lists|listing|listed|launch(?:es)?|premiere:)\b\s+",
    re.I,
)


def _name_before_ticker(raw: str) -> str:
    raw = NAME_PREFIX_RE.sub("", raw or "").strip(" -:|")
    words = raw.split()
    if len(words) > 5:
        raw = " ".join(words[-4:])
    return raw


def extract_from_title(title: str) -> list[tuple[str, str]]:
    """Return unique (ticker, name) pairs from an announcement title."""
    found: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(ticker: str, name: str = "") -> None:
        ticker = normalize_ticker(ticker)
        if not is_project_ticker(ticker) or ticker in seen:
            return
        seen.add(ticker)
        found.append((ticker, name.strip()))

    for name, ticker in NAME_TICKER_RE.findall(title or ""):
        add(ticker, _name_before_ticker(name))

    for ticker, name in PAIR_WITH_NAME_RE.findall(title or ""):
        add(ticker, name)

    for ticker, _quote in PAIR_RE.findall(title or ""):
        add(ticker)

    if not found:
        for ticker in BARE_TICKER_RE.findall(title or ""):
            add(ticker)

    return found


def clean_name(name: str, ticker: str) -> str:
    name = (name or "").strip(" -:|")
    if not name or name.upper() == ticker.upper():
        return ""
    if len(name) <= 2 and len(ticker) > 4:
        return ""
    if LEVERAGE_NAME_RE.search(name):
        return ""
    return name
