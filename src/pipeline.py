from __future__ import annotations

import logging

from src.config import Settings
from src.enrichers.announcement_page import AnnouncementPageEnricher
from src.enrichers.coinmarketcap import CoinMarketCapEnricher
from src.enrichers.coingecko import CoinGeckoEnricher
from src.exchanges import COLLECTORS
from src.http_client import HttpClient
from src.models import TG_STATUS_NO, ListingCandidate, ListingRow, ProjectLinks, format_exchanges
from src.parser import is_recent, to_sheets_datetime, utcnow
from src.sheet import SheetStore
from src.state import StateStore

logger = logging.getLogger(__name__)


class ListingPipeline:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.http = HttpClient(timeout=settings.request_timeout)
        self.state = StateStore(settings.state_file)
        self.coingecko = CoinGeckoEnricher(settings, self.http)
        self.cmc = CoinMarketCapEnricher(settings, self.http)
        self.pages = AnnouncementPageEnricher(self.http)

    def run(self, exchanges: list[str] | None = None) -> list[ListingRow]:
        wanted = [name.lower() for name in (exchanges or self.settings.enabled_exchanges)]
        unknown = [name for name in wanted if name not in COLLECTORS]
        if unknown:
            raise ValueError(f"Unknown exchanges: {', '.join(unknown)}")

        candidates: list[ListingCandidate] = []
        for name in wanted:
            collector = COLLECTORS[name](self.settings, self.http, self.state)
            logger.info("Collecting from %s", collector.name)
            try:
                found = collector.collect()
            except Exception:
                logger.exception("Collector failed: %s", collector.name)
                continue
            logger.info("%s returned %s unique candidates", collector.name, len(found))
            candidates.extend(found)

        candidates = self._merge_by_ticker(candidates)
        dated: list[ListingCandidate] = []
        for candidate in candidates:
            if candidate.listed_at and is_recent(candidate.listed_at, self.settings.lookback_days):
                dated.append(candidate)
                continue
            logger.info(
                "Drop %s: missing or old first-pair date (%s)",
                candidate.ticker,
                candidate.listed_at or "none",
            )
        logger.info("Candidates after recency filter: %s / %s", len(dated), len(candidates))
        candidates = dated
        sheet: SheetStore | None = None
        existing: dict[str, dict] = {}
        if not self.settings.dry_run:
            try:
                sheet = SheetStore(self.settings)
                removed = sheet.compact_duplicates()
                if removed:
                    logger.info("Compacted %s duplicate rows in the sheet", removed)
                existing = sheet.existing_index()
            except Exception:
                logger.exception("Google Sheet is unavailable")
                raise

        fresh: list[ListingCandidate] = []
        for candidate in candidates:
            current = existing.get(candidate.dedupe_key)
            if current is None:
                fresh.append(candidate)
                continue
            merged = format_exchanges(current["exchanges"] + candidate.exchanges)
            already = format_exchanges(current["exchanges"])
            if sheet and merged != already:
                sheet.add_exchanges(current["row"], current["exchanges"] + candidate.exchanges)
                logger.info(
                    "Updated exchanges for %s: %s",
                    candidate.ticker,
                    merged,
                )

        logger.info("Candidates after sheet dedupe: %s / %s", len(fresh), len(candidates))

        rows: list[ListingRow] = []
        for candidate in fresh:
            logger.info("Enriching %s on %s", candidate.ticker, candidate.exchange_label)
            try:
                links = self._enrich(candidate)
                rows.append(self._to_row(candidate, links))
            except Exception:
                logger.exception("Failed to enrich %s", candidate.ticker)

        if sheet and rows:
            try:
                sheet.append_rows(rows)
            except Exception:
                logger.exception("Failed to append %s rows to Google Sheet", len(rows))
                raise
        elif self.settings.dry_run:
            logger.info("DRY_RUN is on, sheet and state were not updated")
            return rows

        self.state.mark_run()
        self.state.save()
        return rows

    @staticmethod
    def _merge_by_ticker(candidates: list[ListingCandidate]) -> list[ListingCandidate]:
        merged: dict[str, ListingCandidate] = {}
        for item in candidates:
            item.ticker = item.ticker.upper()
            if item.exchange and item.exchange not in item.exchanges:
                item.exchanges.append(item.exchange)
            current = merged.get(item.dedupe_key)
            if current is None:
                merged[item.dedupe_key] = item
                continue
            for exchange in item.exchanges:
                if exchange not in current.exchanges:
                    current.exchanges.append(exchange)
            if not current.name and item.name:
                current.name = item.name
            if not current.announcement_url and item.announcement_url:
                current.announcement_url = item.announcement_url
                current.announcement_title = item.announcement_title
            if item.listed_at and (current.listed_at is None or item.listed_at < current.listed_at):
                current.listed_at = item.listed_at
            if current.source == "market" and item.source == "announcement":
                current.source = "announcement"
        return list(merged.values())

    def _enrich(self, candidate: ListingCandidate) -> ProjectLinks:
        links = ProjectLinks(token_name=candidate.name)
        links.merge_from(self.coingecko.enrich(candidate))
        links.merge_from(self.cmc.enrich(candidate))
        missing_core = not links.website or not links.telegram_url or not links.twitter_x_url
        if missing_core and candidate.announcement_url:
            links.merge_from(self.pages.enrich(candidate.announcement_url))
        if not links.token_name:
            links.token_name = candidate.name or candidate.ticker
        return links

    def re_enrich_empty_rows(self) -> int:
        sheet = SheetStore(self.settings)
        targets = sheet.empty_link_rows()
        logger.info("Re-enrich empty rows: %s", len(targets))
        updated = 0
        for item in targets:
            candidate = ListingCandidate(
                ticker=item["ticker"],
                exchange=item.get("exchange") or "",
                name=item.get("token_name") or "",
            )
            logger.info("Re-enriching %s (%s)", candidate.ticker, candidate.name or "-")
            try:
                links = self._enrich(candidate)
            except Exception:
                logger.exception("Re-enrich failed for %s", candidate.ticker)
                continue
            fields = {
                "coinmarketcap_url": links.coinmarketcap_url,
                "coingecko_url": links.coingecko_url,
                "website": links.website,
                "telegram_url": links.telegram_url,
                "twitter_x_url": links.twitter_x_url,
                "linkedin_url": links.linkedin_url,
                "discord_url": links.discord_url,
                "other_social_links": " | ".join(links.other_social_links),
            }
            if any(fields.values()):
                sheet.update_listing_links(item["row"], fields)
                updated += 1
                logger.info(
                    "  filled %s site=%s tg=%s x=%s cmc=%s",
                    candidate.ticker,
                    links.website or "-",
                    links.telegram_url or "-",
                    links.twitter_x_url or "-",
                    links.coinmarketcap_url or "-",
                )
        return updated

    def _to_row(self, candidate: ListingCandidate, links: ProjectLinks) -> ListingRow:
        return ListingRow(
            token_name=links.token_name or candidate.ticker,
            ticker=candidate.ticker,
            exchange=candidate.exchange_label,
            coinmarketcap_url=links.coinmarketcap_url,
            coingecko_url=links.coingecko_url,
            website=links.website,
            telegram_url=links.telegram_url,
            twitter_x_url=links.twitter_x_url,
            linkedin_url=links.linkedin_url,
            discord_url=links.discord_url,
            other_social_links=" | ".join(links.other_social_links),
            announcement_url=candidate.announcement_url,
            listed_at=to_sheets_datetime(candidate.listed_at, self.settings.timezone),
            collected_at=to_sheets_datetime(utcnow(), self.settings.timezone),
            source=candidate.source,
            tg_processed=TG_STATUS_NO,
        )
