from __future__ import annotations

import asyncio
import logging
import re

from src.config import Settings
from src.models import TG_STATUS_ERROR, TG_STATUS_SKIP, TG_STATUS_YES
from src.sheet import SheetStore

logger = logging.getLogger(__name__)

LONG_FLOOD_WAIT_SEC = 5 * 60


class StopAdminsForToday(Exception):
    def __init__(self, wait_seconds: int) -> None:
        self.wait_seconds = wait_seconds
        super().__init__(f"FloodWait {wait_seconds}s exceeds {LONG_FLOOD_WAIT_SEC}s")


def normalize_chat_ref(chat: str):
    chat = str(chat).strip()
    if re.fullmatch(r"-?\d+", chat):
        return int(chat)
    match = re.search(r"(?:t\.me|telegram\.me)/(\+?[\w-]+)", chat, flags=re.I)
    if match:
        token = match.group(1)
        return chat if token.startswith("+") else "@" + token
    return chat if chat.startswith("@") else "@" + chat


def display_name(user) -> str:
    return (user.first_name or "").strip()


def admin_row(project: dict, user, role: str, custom_role: str) -> list[str]:
    return [
        (user.username or "").strip(),
        project.get("ticker") or "",
        project.get("token_name") or "",
        project.get("telegram_url") or "",
        role,
        (custom_role or "").strip(),
        display_name(user),
    ]


def build_client(settings: Settings):
    from pyrogram import Client

    data = settings.telegram_user_session()
    api_id = data.get("api_id")
    api_hash = data.get("api_hash")
    session_string = data.get("session_string")
    if not api_id or not api_hash or not session_string:
        raise ValueError(
            "TELEGRAM_USER_JSON is incomplete. Run python tg_auth.py and put the JSON into .env"
        )
    return Client(
        name="listings_user",
        api_id=int(api_id),
        api_hash=str(api_hash),
        session_string=str(session_string),
        in_memory=True,
        no_updates=True,
    )


async def collect_admins(client, chat, project: dict) -> list[list[str]]:
    from pyrogram import enums

    rows: list[list[str]] = []
    async for member in client.get_chat_members(chat.id, filter=enums.ChatMembersFilter.ADMINISTRATORS):
        user = member.user
        if user is None or user.is_bot:
            continue
        role = "owner" if member.status == enums.ChatMemberStatus.OWNER else "admin"
        custom_role = (member.custom_title or "").strip()
        row = admin_row(project, user, role, custom_role)
        if not row[0] and not row[6]:
            continue
        rows.append(row)
        logger.info("  %s %s %s", row[0] or "-", role, row[6] or "")
    return rows


async def process_project(client, project: dict, settings: Settings) -> dict:
    from pyrogram import enums

    chat_ref = normalize_chat_ref(project["telegram_url"])
    chat = await client.get_chat(chat_ref)
    title = chat.title or chat.first_name or str(chat.id)

    if chat.type == enums.ChatType.CHANNEL:
        if not chat.linked_chat:
            logger.info("Skip channel without discussion chat: %s", title)
            return {"processed": TG_STATUS_SKIP, "admins": []}
        logger.info("Using discussion chat of channel %s", title)
        return {
            "processed": TG_STATUS_YES,
            "admins": await collect_admins(client, chat.linked_chat, project),
        }

    group_types = {enums.ChatType.GROUP, enums.ChatType.SUPERGROUP}
    if hasattr(enums.ChatType, "FORUM"):
        group_types.add(enums.ChatType.FORUM)
    if chat.type not in group_types:
        logger.info("Skip non-group chat %s (%s)", title, chat.type)
        return {"processed": TG_STATUS_SKIP, "admins": []}

    if settings.telegram_join_chats:
        try:
            await client.join_chat(chat_ref)
        except Exception as exc:
            logger.info("Join skipped/failed for %s: %s", chat_ref, exc)

    return {
        "processed": TG_STATUS_YES,
        "admins": await collect_admins(client, chat, project),
    }


async def process_project_with_retry(client, project: dict, settings: Settings) -> dict:
    from pyrogram.errors import FloodWait

    while True:
        try:
            return await process_project(client, project, settings)
        except FloodWait as exc:
            wait_for = int(getattr(exc, "value", 5)) + 1
            if wait_for > LONG_FLOOD_WAIT_SEC:
                raise StopAdminsForToday(wait_for) from exc
            logger.warning("FloodWait: sleeping %s seconds", wait_for)
            await asyncio.sleep(wait_for)


async def _run(settings: Settings, sheet: SheetStore) -> dict:
    pending = sheet.pending_telegram_rows()
    stats = {"pending": len(pending), "yes": 0, "skip": 0, "error": 0, "admins": 0, "stopped": 0}
    if not pending:
        logger.info("No unprocessed Telegram groups in the sheet")
        return stats

    logger.info("Telegram admin parse: %s unprocessed chats", len(pending))
    client = build_client(settings)
    async with client:
        for index, project in enumerate(pending):
            ticker = project["ticker"] or "?"
            logger.info(
                "Telegram chat %s/%s: %s %s",
                index + 1,
                len(pending),
                ticker,
                project["telegram_url"],
            )
            try:
                result = await process_project_with_retry(client, project, settings)
            except StopAdminsForToday as exc:
                minutes = exc.wait_seconds / 60
                logger.warning(
                    "Telegram FloodWait is %.0f minutes. Stopping admin parse for today. "
                    "Current chat %s and remaining chats stay unprocessed until the next run",
                    minutes,
                    project["telegram_url"],
                )
                stats["stopped"] = 1
                break
            except Exception:
                logger.exception("Telegram admin parse failed for %s", project["telegram_url"])
                result = {"processed": TG_STATUS_ERROR, "admins": []}
            added = sheet.append_admin_rows(result.get("admins") or [])
            sheet.update_telegram_processed(project["row"], result["processed"])
            stats[result["processed"]] = stats.get(result["processed"], 0) + 1
            stats["admins"] = stats.get("admins", 0) + added
            if index < len(pending) - 1:
                await asyncio.sleep(settings.telegram_admin_delay)
    logger.info(
        "Telegram admin parse done: yes=%s skip=%s error=%s admins=%s stopped=%s",
        stats.get("yes", 0),
        stats.get("skip", 0),
        stats.get("error", 0),
        stats.get("admins", 0),
        stats.get("stopped", 0),
    )
    return stats


def run_telegram_admins(settings: Settings, sheet: SheetStore | None = None) -> dict:
    if not settings.telegram_user_session():
        logger.warning("Telegram user session is empty. Run python tg_auth.py first")
        return {"pending": 0, "yes": 0, "skip": 0, "error": 0}
    store = sheet or SheetStore(settings)
    return asyncio.run(_run(settings, store))
