from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = ROOT_DIR / ".env"


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _as_int(value: str | None, default: int) -> int:
    if value is None or value.strip() == "":
        return default
    return int(value)


def _as_list(value: str | None, default: list[str]) -> list[str]:
    if value is None or value.strip() == "":
        return default
    return [item.strip().lower() for item in value.split(",") if item.strip()]


@dataclass(slots=True)
class Settings:
    google_service_account_file: Path | None
    google_service_account_json: str
    google_sheet_id: str
    google_worksheet_name: str
    google_admins_worksheet_name: str
    coingecko_api_key: str
    coingecko_api_plan: str
    coinmarketcap_api_key: str
    mexc_api_key: str
    mexc_api_secret: str
    kucoin_api_key: str
    kucoin_api_secret: str
    kucoin_api_passphrase: str
    gate_api_key: str
    gate_api_secret: str
    okx_api_key: str
    okx_api_secret: str
    okx_api_passphrase: str
    lookback_days: int
    schedule_cron: str
    timezone_name: str
    enabled_exchanges: list[str]
    state_file: Path
    log_file: Path
    log_level: str
    dry_run: bool
    request_timeout: int
    skip_tickers: set[str]
    telegram_bot_token: str
    telegram_chat_id: str
    telegram_user_json: str
    telegram_user_json_file: Path | None
    telegram_admin_delay: int
    telegram_join_chats: bool

    @property
    def timezone(self) -> ZoneInfo:
        for name in (self.timezone_name, "Europe/Kyiv", "Europe/Kiev"):
            try:
                return ZoneInfo(name)
            except Exception:
                continue
        return ZoneInfo("UTC")

    def google_service_account_info(self) -> dict:
        if self.google_service_account_json.strip():
            return json.loads(self.google_service_account_json)
        if self.google_service_account_file and self.google_service_account_file.exists():
            return json.loads(self.google_service_account_file.read_text(encoding="utf-8"))
        raise FileNotFoundError(
            "Google service account is missing. Set GOOGLE_SERVICE_ACCOUNT_FILE "
            "or GOOGLE_SERVICE_ACCOUNT_JSON in .env"
        )

    def telegram_user_session(self) -> dict:
        raw = self.telegram_user_json
        if not raw and self.telegram_user_json_file and self.telegram_user_json_file.exists():
            raw = self.telegram_user_json_file.read_text(encoding="utf-8")
        if not raw:
            return {}
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("TELEGRAM_USER_JSON must be a JSON object")
        return data


def load_settings(env_path: Path | None = None) -> Settings:
    load_dotenv(env_path or DEFAULT_ENV_PATH, override=False)

    sa_file = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip()
    state_file = os.getenv("STATE_FILE", "").strip() or str(ROOT_DIR / "data" / "state.json")
    log_file = os.getenv("LOG_FILE", "").strip() or str(ROOT_DIR / "data" / "collector.log")
    user_json_file = os.getenv("TELEGRAM_USER_JSON_FILE", "").strip()

    return Settings(
        google_service_account_file=Path(sa_file) if sa_file else None,
        google_service_account_json=os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip(),
        google_sheet_id=os.getenv("GOOGLE_SHEET_ID", "").strip(),
        google_worksheet_name=os.getenv("GOOGLE_WORKSHEET_NAME", "Listings").strip() or "Listings",
        google_admins_worksheet_name=os.getenv("GOOGLE_ADMINS_WORKSHEET_NAME", "Admins").strip() or "Admins",
        coingecko_api_key=os.getenv("COINGECKO_API_KEY", "").strip(),
        coingecko_api_plan=os.getenv("COINGECKO_API_PLAN", "demo").strip().lower() or "demo",
        coinmarketcap_api_key=os.getenv("COINMARKETCAP_API_KEY", "").strip(),
        mexc_api_key=os.getenv("MEXC_API_KEY", "").strip(),
        mexc_api_secret=os.getenv("MEXC_API_SECRET", "").strip(),
        kucoin_api_key=os.getenv("KUCOIN_API_KEY", "").strip(),
        kucoin_api_secret=os.getenv("KUCOIN_API_SECRET", "").strip(),
        kucoin_api_passphrase=os.getenv("KUCOIN_API_PASSPHRASE", "").strip(),
        gate_api_key=os.getenv("GATE_API_KEY", "").strip(),
        gate_api_secret=os.getenv("GATE_API_SECRET", "").strip(),
        okx_api_key=os.getenv("OKX_API_KEY", "").strip(),
        okx_api_secret=os.getenv("OKX_API_SECRET", "").strip(),
        okx_api_passphrase=os.getenv("OKX_API_PASSPHRASE", "").strip(),
        lookback_days=max(1, _as_int(os.getenv("LOOKBACK_DAYS"), 7)),
        schedule_cron=os.getenv("SCHEDULE_CRON", "0 8 * * *").strip() or "0 8 * * *",
        timezone_name=os.getenv("TIMEZONE", "Europe/Kyiv").strip() or "Europe/Kyiv",
        enabled_exchanges=_as_list(
            os.getenv("ENABLED_EXCHANGES"),
            ["mexc", "kucoin", "gate", "okx", "binance"],
        ),
        state_file=Path(state_file),
        log_file=Path(log_file),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        dry_run=_as_bool(os.getenv("DRY_RUN"), False),
        request_timeout=_as_int(os.getenv("REQUEST_TIMEOUT"), 30),
        skip_tickers={item.upper() for item in _as_list(os.getenv("SKIP_TICKERS"), [])},
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        telegram_user_json=os.getenv("TELEGRAM_USER_JSON", "").strip(),
        telegram_user_json_file=Path(user_json_file) if user_json_file else None,
        telegram_admin_delay=max(1, _as_int(os.getenv("TELEGRAM_ADMIN_DELAY"), 3)),
        telegram_join_chats=_as_bool(os.getenv("TELEGRAM_JOIN_CHATS"), False),
    )
