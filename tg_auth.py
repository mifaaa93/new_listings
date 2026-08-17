"""Interactive Telegram login. Prints a JSON session string for TELEGRAM_USER_JSON."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
ENV_PATH = ROOT / ".env"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Authorize one Telegram account and print session JSON")
    parser.add_argument("--write-env", action="store_true", help="Write TELEGRAM_USER_JSON into .env")
    parser.add_argument("--write-file", default="", help="Also save JSON to this file")
    return parser.parse_args()


def upsert_env(key: str, value: str) -> None:
    line = f"{key}='{value}'"
    if ENV_PATH.exists():
        text = ENV_PATH.read_text(encoding="utf-8")
        pattern = re.compile(rf"^{re.escape(key)}=.*$", re.M)
        if pattern.search(text):
            ENV_PATH.write_text(pattern.sub(line, text), encoding="utf-8")
            return
        if not text.endswith("\n"):
            text += "\n"
        ENV_PATH.write_text(text + line + "\n", encoding="utf-8")
        return
    ENV_PATH.write_text(line + "\n", encoding="utf-8")


async def authorize() -> dict:
    from pyrogram import Client

    api_id = os.getenv("TELEGRAM_API_ID", "").strip()
    api_hash = os.getenv("TELEGRAM_API_HASH", "").strip()
    phone = os.getenv("TELEGRAM_PHONE", "").strip() or None
    if not api_id or not api_hash:
        raise SystemExit("Set TELEGRAM_API_ID and TELEGRAM_API_HASH in .env (https://my.telegram.org)")

    async with Client(
        name="tg_auth",
        api_id=int(api_id),
        api_hash=api_hash,
        phone_number=phone,
        in_memory=True,
    ) as client:
        me = await client.get_me()
        session_string = await client.export_session_string()
        print(f"Logged in as {me.first_name} (@{me.username or '-'}) id={me.id}")
        return {
            "api_id": int(api_id),
            "api_hash": api_hash,
            "session_string": session_string,
        }


def main() -> int:
    load_dotenv(ENV_PATH)
    args = parse_args()
    payload = asyncio.run(authorize())
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    print()
    print("Put this into .env:")
    print(f"TELEGRAM_USER_JSON='{raw}'")
    if args.write_env:
        upsert_env("TELEGRAM_USER_JSON", raw)
        print(f"Updated {ENV_PATH}")
    if args.write_file:
        path = Path(args.write_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
