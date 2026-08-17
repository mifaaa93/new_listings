from __future__ import annotations

import html
import logging
import time
import traceback
from collections import OrderedDict
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"
MAX_LEN = 4000
SAFE_LEN = 3800
MAX_MESSAGES_PER_MINUTE = 20
SENDER_LOGGER = "src.telegram_log.sender"

SECTION_ORDER = (
    "Start",
    "Parser",
    "MEXC",
    "KuCoin",
    "Gate",
    "OKX",
    "Binance",
    "Sheet",
    "Enrich",
    "Telegram",
    "Result",
    "Scheduler",
    "App",
)

EXCHANGE_TITLES = ("MEXC", "KuCoin", "Gate", "OKX", "Binance")


def escape(text: str) -> str:
    return html.escape(text or "", quote=False)


def code(text: str) -> str:
    return f"<code>{escape(text)}</code>"


def bold(text: str) -> str:
    return f"<b>{escape(text)}</b>"


def quote(text: str, expandable: bool = False) -> str:
    open_tag = "<blockquote expandable>" if expandable else "<blockquote>"
    return f"{open_tag}{escape(text)}</blockquote>"


def pre(text: str) -> str:
    return f"<pre>{escape(text)}</pre>"


class RateLimiter:
    def __init__(self, max_messages: int = MAX_MESSAGES_PER_MINUTE, window_sec: float = 60.0) -> None:
        self.max_messages = max_messages
        self.window_sec = window_sec
        self.sent: list[float] = []

    def wait(self) -> None:
        while True:
            now = time.monotonic()
            self.sent = [stamp for stamp in self.sent if now - stamp < self.window_sec]
            if len(self.sent) < self.max_messages:
                self.sent.append(now)
                return
            time.sleep(self.window_sec - (now - self.sent[0]) + 0.05)


class TelegramNotifier:
    def __init__(self, token: str, chat_id: str) -> None:
        self.token = token.strip()
        self.chat_id = str(chat_id).strip()
        self.sections: OrderedDict[str, list[str]] = OrderedDict()
        self.limiter = RateLimiter()
        self._log = logging.getLogger(SENDER_LOGGER)

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    def enqueue(self, section: str, line: str) -> None:
        if not self.enabled or not line.strip():
            return
        self.sections.setdefault(section, []).append(line.rstrip())
        if self._buffered_len() >= SAFE_LEN:
            self.flush()

    def send_now(self, text: str) -> None:
        if not self.enabled or not text.strip():
            return
        self._send_html(text)

    def flush(self) -> None:
        if not self.sections:
            return
        blocks = self._render_sections()
        self.sections.clear()
        for message in _pack_blocks(blocks):
            self._send_html(message)

    def _buffered_len(self) -> int:
        return sum(len(line) + 1 for lines in self.sections.values() for line in lines)

    def _render_sections(self) -> list[str]:
        titles = [title for title in SECTION_ORDER if title in self.sections]
        titles.extend(title for title in self.sections if title not in SECTION_ORDER)
        blocks: list[str] = []
        for title in titles:
            lines = self.sections.get(title) or []
            if not lines:
                continue
            blocks.extend(_section_blocks(title, lines))
        return blocks

    def _send_html(self, text: str) -> None:
        for chunk in _split_html(text):
            self.limiter.wait()
            try:
                response = self._post(chunk)
                if response.status_code == 429:
                    wait_for = 3
                    try:
                        wait_for = int(response.json().get("parameters", {}).get("retry_after") or 3)
                    except Exception:
                        pass
                    time.sleep(min(max(wait_for, 3), 30))
                    self.limiter.wait()
                    response = self._post(chunk)
                if not response.ok:
                    self._log.warning(
                        "Telegram send failed: %s %s",
                        response.status_code,
                        response.text[:300],
                    )
            except Exception as exc:
                self._log.warning("Telegram send error: %s", exc)

    def _post(self, text: str) -> requests.Response:
        return requests.post(
            TELEGRAM_API.format(token=self.token),
            data={
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=20,
        )


class TelegramLogHandler(logging.Handler):
    def __init__(self, notifier: TelegramNotifier, tz: ZoneInfo | None = None) -> None:
        super().__init__()
        self.notifier = notifier
        self.tz = tz

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == SENDER_LOGGER:
            return False
        if record.levelno >= logging.WARNING:
            return True
        return record.name.startswith("src") or record.name == "__main__"

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.levelno >= logging.ERROR:
                self.notifier.send_now(format_alert(record, self.tz, "ERROR"))
            elif record.levelno >= logging.WARNING:
                self.notifier.send_now(format_alert(record, self.tz, "WARN"))
            else:
                self.notifier.enqueue(section_for(record), format_info_line(record, self.tz))
        except Exception:
            self.handleError(record)


def attach_telegram_logging(
    notifier: TelegramNotifier,
    level: str = "INFO",
    tz: ZoneInfo | None = None,
) -> TelegramLogHandler | None:
    if not notifier.enabled:
        return None
    handler = TelegramLogHandler(notifier, tz=tz)
    handler.setLevel(getattr(logging, level.upper(), logging.INFO))
    logging.getLogger().addHandler(handler)
    return handler


def section_for(record: logging.LogRecord) -> str:
    name = record.name
    message = record.getMessage()
    lowered = message.lower()

    if name.startswith("src.exchanges.mexc"):
        return "MEXC"
    if name.startswith("src.exchanges.kucoin"):
        return "KuCoin"
    if name.startswith("src.exchanges.gate"):
        return "Gate"
    if name.startswith("src.exchanges.okx"):
        return "OKX"
    if name.startswith("src.exchanges.binance"):
        return "Binance"

    for title in EXCHANGE_TITLES:
        if message.startswith(f"{title}:") or message.startswith(f"Collecting from {title}"):
            return title
        if f"{title} returned" in message:
            return title

    if name.startswith("src.tg_admins") or name.endswith("tg_admins"):
        return "Telegram"
    if name.startswith("src.enrichers") or "enrich" in lowered:
        return "Enrich"
    if name.startswith("src.sheet") or "sheet" in lowered or "dedupe" in lowered or "compacted" in lowered:
        return "Sheet"
    if name == "__main__":
        if message.startswith("Done") or message.startswith("  "):
            return "Result"
        if "scheduler" in lowered:
            return "Scheduler"
        return "Start"
    if name.startswith("src.pipeline"):
        return "Parser"
    if name.startswith("src."):
        return "Parser"
    return "App"


def format_info_line(record: logging.LogRecord, tz: ZoneInfo | None = None) -> str:
    return f"{code(_stamp(record, tz))} {escape(record.getMessage())}"


def format_alert(record: logging.LogRecord, tz: ZoneInfo | None, title: str) -> str:
    parts = [
        f"{bold(title)} · {code(record.name)} · {code(_stamp(record, tz))}",
        quote(record.getMessage()),
    ]
    extra = ""
    if record.exc_info:
        extra = "".join(traceback.format_exception(*record.exc_info)).strip()
    elif record.exc_text:
        extra = record.exc_text.strip()
    if extra:
        parts.append(pre(extra))
    return "\n".join(parts)


def test_message() -> str:
    return "\n".join(
        [
            f"{bold('Start')}\n<blockquote>{code('12:00:00')} Parser started</blockquote>",
            f"{bold('MEXC')}\n<blockquote>{code('12:00:01')} 4 candidates</blockquote>",
            f"{bold('Result')}\n<blockquote>{code('12:00:02')} New rows: 0</blockquote>",
        ]
    )


def _stamp(record: logging.LogRecord, tz: ZoneInfo | None) -> str:
    return datetime.fromtimestamp(record.created, tz=tz).strftime("%H:%M:%S")


def _section_blocks(title: str, lines: list[str]) -> list[str]:
    header = bold(title)
    blocks: list[str] = []
    chunk: list[str] = []
    overhead = len(header) + len("<blockquote></blockquote>") + 2

    def close() -> None:
        if not chunk:
            return
        blocks.append(f"{header}\n<blockquote>{chr(10).join(chunk)}</blockquote>")
        chunk.clear()

    for line in lines:
        projected = overhead + sum(len(item) + 1 for item in chunk) + len(line) + 1
        if chunk and projected > SAFE_LEN:
            close()
        if len(header) + len(line) + overhead > SAFE_LEN:
            blocks.append(f"{header}\n<blockquote>{line[: SAFE_LEN - overhead - 10]}</blockquote>")
            continue
        chunk.append(line)
    close()
    return blocks


def _pack_blocks(blocks: list[str]) -> list[str]:
    messages: list[str] = []
    current = ""
    for block in blocks:
        extra = ("\n\n" if current else "") + block
        if current and len(current) + len(extra) > SAFE_LEN:
            messages.append(current)
            current = block
        else:
            current += extra
    if current:
        messages.append(current)
    return messages


def _split_html(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= MAX_LEN:
        return [text]
    chunks: list[str] = []
    current = ""
    for block in text.split("\n\n"):
        extra = ("\n\n" if current else "") + block
        if current and len(current) + len(extra) > MAX_LEN:
            chunks.append(current)
            current = block if len(block) <= MAX_LEN else block[:MAX_LEN]
        elif len(extra) > MAX_LEN and not current:
            chunks.append(extra[:MAX_LEN])
            current = ""
        else:
            current += extra
    if current:
        chunks.append(current)
    return chunks
