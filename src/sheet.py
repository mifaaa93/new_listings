from __future__ import annotations

import logging

import gspread
from google.oauth2.service_account import Credentials

from src.config import Settings
from src.models import SHEET_HEADERS, ListingRow, format_exchanges, parse_exchanges

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


class SheetStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        info = settings.google_service_account_info()
        credentials = Credentials.from_service_account_info(info, scopes=SCOPES)
        client = gspread.authorize(credentials)
        if not settings.google_sheet_id:
            raise ValueError("GOOGLE_SHEET_ID is empty")
        try:
            spreadsheet = client.open_by_key(settings.google_sheet_id)
        except Exception as exc:
            email = info.get("client_email", "the service account")
            raise PermissionError(
                "No access to the Google Sheet. Open the spreadsheet and share it "
                f"with {email} as Editor."
            ) from exc
        try:
            self.worksheet = spreadsheet.worksheet(settings.google_worksheet_name)
        except gspread.WorksheetNotFound:
            self.worksheet = spreadsheet.add_worksheet(
                settings.google_worksheet_name,
                rows=1000,
                cols=len(SHEET_HEADERS),
            )
        self._ensure_headers()
        self._format_datetime_columns()

    def _format_datetime_columns(self) -> None:
        listed_col = chr(ord("A") + SHEET_HEADERS.index("listed_at"))
        collected_col = chr(ord("A") + SHEET_HEADERS.index("collected_at"))
        self.worksheet.format(
            f"{listed_col}:{collected_col}",
            {
                "numberFormat": {
                    "type": "DATE_TIME",
                    "pattern": "yyyy-mm-dd hh:mm:ss",
                }
            },
        )

    def _ensure_headers(self) -> None:
        values = self.worksheet.get_all_values()
        if not values:
            self.worksheet.append_row(SHEET_HEADERS, value_input_option="USER_ENTERED")
            return
        current = values[0]
        if current[: len(SHEET_HEADERS)] != SHEET_HEADERS:
            self.worksheet.update(
                range_name="A1",
                values=[SHEET_HEADERS],
                value_input_option="USER_ENTERED",
            )

    def existing_index(self) -> dict[str, dict]:
        values = self.worksheet.get_all_values()
        index: dict[str, dict] = {}
        for row_number, row in enumerate(values[1:], start=2):
            ticker = (row[1] if len(row) > 1 else "").strip().upper()
            if not ticker:
                continue
            exchanges = parse_exchanges(row[2] if len(row) > 2 else "")
            if ticker not in index:
                index[ticker] = {"row": row_number, "exchanges": exchanges}
        return index

    def existing_keys(self) -> set[str]:
        return set(self.existing_index())

    def compact_duplicates(self) -> int:
        """Keep one row per ticker and merge exchange names. Returns removed row count."""
        values = self.worksheet.get_all_values()
        if len(values) <= 2:
            return 0

        keep: dict[str, dict] = {}
        extras: list[int] = []
        for row_number, row in enumerate(values[1:], start=2):
            ticker = (row[1] if len(row) > 1 else "").strip().upper()
            if not ticker:
                continue
            exchanges = parse_exchanges(row[2] if len(row) > 2 else "")
            current = keep.get(ticker)
            if current is None:
                keep[ticker] = {"row": row_number, "exchanges": exchanges}
                continue
            current["exchanges"].extend(exchanges)
            extras.append(row_number)

        if not extras and all(
            format_exchanges(item["exchanges"])
            == (values[item["row"] - 1][2] if len(values[item["row"] - 1]) > 2 else "")
            for item in keep.values()
        ):
            return 0

        for item in keep.values():
            merged = format_exchanges(item["exchanges"])
            current = values[item["row"] - 1][2] if len(values[item["row"] - 1]) > 2 else ""
            if merged != current:
                self.worksheet.update_cell(item["row"], 3, merged)

        for row_number in sorted(extras, reverse=True):
            self.worksheet.delete_rows(row_number)
        if extras:
            logger.info("Removed %s duplicate sheet rows", len(extras))
        return len(extras)

    def add_exchanges(self, row_number: int, exchanges: list[str]) -> None:
        self.worksheet.update_cell(row_number, 3, format_exchanges(exchanges))

    def append_rows(self, rows: list[ListingRow]) -> None:
        if not rows:
            return
        payload = [row.as_sheet_row() for row in rows]
        self.worksheet.append_rows(payload, value_input_option="USER_ENTERED")
        logger.info("Appended %s rows to Google Sheet", len(payload))
