from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


class StateStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.data: dict = {"exchanges": {}, "last_run_at": None}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(loaded, dict):
            self.data.update(loaded)
            self.data.setdefault("exchanges", {})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def known_symbols(self, exchange: str) -> set[str]:
        bucket = self.data.get("exchanges", {}).get(exchange, {})
        return {str(item).upper() for item in bucket.get("symbols", [])}

    def replace_symbols(self, exchange: str, symbols: set[str]) -> None:
        self.data.setdefault("exchanges", {})
        self.data["exchanges"][exchange] = {
            "symbols": sorted(symbol.upper() for symbol in symbols),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    def mark_run(self) -> None:
        self.data["last_run_at"] = datetime.now(timezone.utc).isoformat()
