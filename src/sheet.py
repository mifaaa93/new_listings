from __future__ import annotations

import logging

import gspread
from google.oauth2.service_account import Credentials

from src.config import Settings
from src.models import (
    ADMIN_SHEET_HEADERS,
    SHEET_HEADERS,
    TG_PENDING_STATUSES,
    ListingRow,
    format_exchanges,
    parse_exchanges,
)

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
        self.admins_worksheet = self._open_or_create_admins(spreadsheet)

    def _open_or_create_admins(self, spreadsheet):
        name = self.settings.google_admins_worksheet_name
        try:
            worksheet = spreadsheet.worksheet(name)
        except gspread.WorksheetNotFound:
            worksheet = spreadsheet.add_worksheet(
                name,
                rows=2000,
                cols=len(ADMIN_SHEET_HEADERS),
            )
        values = worksheet.get_all_values()
        if not values:
            worksheet.append_row(ADMIN_SHEET_HEADERS, value_input_option="USER_ENTERED")
        elif values[0][: len(ADMIN_SHEET_HEADERS)] != ADMIN_SHEET_HEADERS:
            missing = [item for item in ADMIN_SHEET_HEADERS if item not in values[0]]
            if missing:
                header = values[0] + missing
                if worksheet.col_count < len(header):
                    worksheet.resize(cols=len(header))
                worksheet.update(range_name="A1", values=[header], value_input_option="USER_ENTERED")
            elif not values[0]:
                worksheet.update(range_name="A1", values=[ADMIN_SHEET_HEADERS], value_input_option="USER_ENTERED")
        return worksheet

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
        missing = [name for name in SHEET_HEADERS if name not in current]
        if not missing:
            return
        new_header = current + missing
        if self.worksheet.col_count < len(new_header):
            self.worksheet.resize(cols=len(new_header))
        self.worksheet.update(
            range_name="A1",
            values=[new_header],
            value_input_option="USER_ENTERED",
        )
        logger.info("Added sheet columns: %s", ", ".join(missing))

    def _col(self, header: str) -> int | None:
        headers = self.worksheet.row_values(1)
        if header not in headers:
            return None
        return headers.index(header) + 1

    def pending_telegram_rows(self) -> list[dict]:
        values = self.worksheet.get_all_values()
        if not values:
            return []
        headers = values[0]

        def cell(row: list[str], name: str) -> str:
            if name not in headers:
                return ""
            idx = headers.index(name)
            return row[idx].strip() if idx < len(row) else ""

        pending: list[dict] = []
        for row_number, row in enumerate(values[1:], start=2):
            url = cell(row, "telegram_url")
            if not url:
                continue
            status = cell(row, "tg_processed").lower()
            if status not in TG_PENDING_STATUSES:
                continue
            pending.append(
                {
                    "row": row_number,
                    "ticker": cell(row, "ticker"),
                    "token_name": cell(row, "token_name"),
                    "telegram_url": url,
                    "tg_processed": status,
                }
            )
        return pending

    def empty_link_rows(self) -> list[dict]:
        values = self.worksheet.get_all_values()
        if not values:
            return []
        headers = values[0]

        def cell(row: list[str], name: str) -> str:
            if name not in headers:
                return ""
            idx = headers.index(name)
            return row[idx].strip() if idx < len(row) else ""

        rows: list[dict] = []
        for row_number, row in enumerate(values[1:], start=2):
            ticker = cell(row, "ticker")
            if not ticker:
                continue
            if cell(row, "website") or cell(row, "telegram_url") or cell(row, "twitter_x_url") or cell(
                row, "coingecko_url"
            ) or cell(row, "coinmarketcap_url"):
                continue
            rows.append(
                {
                    "row": row_number,
                    "ticker": ticker,
                    "token_name": cell(row, "token_name"),
                    "exchange": cell(row, "exchange"),
                }
            )
        return rows

    def update_listing_links(self, row_number: int, fields: dict[str, str]) -> None:
        payload = []
        for name, value in fields.items():
            if not value:
                continue
            col = self._col(name)
            if col is None:
                continue
            payload.append(gspread.Cell(row_number, col, value))
        if payload:
            self.worksheet.update_cells(payload, value_input_option="USER_ENTERED")

    def update_telegram_processed(self, row_number: int, processed: str) -> None:
        col = self._col("tg_processed")
        if col is None:
            return
        self.worksheet.update_cell(row_number, col, processed)

    def existing_admin_keys(self) -> set[str]:
        values = self.admins_worksheet.get_all_values()
        if not values:
            return set()
        headers = values[0]

        def cell(row: list[str], name: str) -> str:
            if name not in headers:
                return ""
            idx = headers.index(name)
            return (row[idx] if idx < len(row) else "").strip().lower()

        keys: set[str] = set()
        for row in values[1:]:
            username = cell(row, "contact_username")
            link = cell(row, "telegram_group_link")
            role = cell(row, "contact_role")
            if username or link:
                keys.add(f"{username}|{link}|{role}")
        return keys

    def append_admin_rows(self, rows: list[list[str]]) -> int:
        if not rows:
            return 0
        existing = self.existing_admin_keys()
        fresh: list[list[str]] = []
        for row in rows:
            username = (row[0] if row else "").strip().lower()
            link = (row[3] if len(row) > 3 else "").strip().lower()
            role = (row[4] if len(row) > 4 else "").strip().lower()
            key = f"{username}|{link}|{role}"
            if key in existing:
                continue
            existing.add(key)
            fresh.append(row)
        if not fresh:
            return 0
        used = max(len(self.admins_worksheet.get_all_values()), 1)
        last_col = chr(ord("A") + len(ADMIN_SHEET_HEADERS) - 1)
        self.admins_worksheet.append_rows(
            fresh,
            value_input_option="USER_ENTERED",
            insert_data_option="INSERT_ROWS",
            table_range=f"A1:{last_col}{used}",
        )
        logger.info("Appended %s admin rows", len(fresh))
        return len(fresh)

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
