from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from src.config import load_settings
from src.pipeline import ListingPipeline
from src.telegram_log import TelegramNotifier, attach_telegram_logging, test_message
from src.tg_admins import run_telegram_admins


def setup_logging(level: str, log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    root.addHandler(console)
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect new exchange listings into Google Sheets")
    parser.add_argument("--once", action="store_true", help="Run one collection cycle and exit (default)")
    parser.add_argument("--daemon", action="store_true", help="Run now, then repeat on SCHEDULE_CRON")
    parser.add_argument("--dry-run", action="store_true", help="Collect and enrich, but do not write to the sheet")
    parser.add_argument(
        "--exchanges",
        default="",
        help="Comma-separated subset: mexc,kucoin,gate,okx,binance",
    )
    parser.add_argument("--lookback-days", type=int, default=0, help="Override LOOKBACK_DAYS")
    parser.add_argument("--telegram-test", action="store_true", help="Send a test message to Telegram and exit")
    parser.add_argument(
        "--tg-admins",
        action="store_true",
        help="Only parse Telegram owners/admins for unprocessed rows",
    )
    parser.add_argument(
        "--skip-tg-admins",
        action="store_true",
        help="Skip Telegram admin parse after listings",
    )
    parser.add_argument(
        "--re-enrich",
        action="store_true",
        help="Fill empty website/social/CG/CMC cells for existing listing rows",
    )
    return parser.parse_args()


def run_tg_admins(settings) -> None:
    log = logging.getLogger(__name__)
    try:
        stats = run_telegram_admins(settings)
        log.info(
            "Telegram admins: pending=%s yes=%s skip=%s error=%s rows=%s stopped=%s",
            stats.get("pending", 0),
            stats.get("yes", 0),
            stats.get("skip", 0),
            stats.get("error", 0),
            stats.get("admins", 0),
            stats.get("stopped", 0),
        )
    except Exception:
        log.exception("Telegram admin parse failed")
        raise


def run_cycle(
    settings,
    exchanges: list[str] | None,
    notifier: TelegramNotifier | None = None,
    parse_admins: bool = True,
) -> None:
    log = logging.getLogger(__name__)
    try:
        rows = ListingPipeline(settings).run(exchanges)
        log.info("Done. New rows: %s", len(rows))
        for row in rows:
            log.info(
                "  %s %s @ %s | site=%s tg=%s x=%s",
                row.ticker,
                row.token_name,
                row.exchange,
                row.website or "-",
                row.telegram_url or "-",
                row.twitter_x_url or "-",
            )
        if parse_admins and not settings.dry_run:
            run_tg_admins(settings)
    except Exception:
        log.exception("Collector run failed")
        raise
    finally:
        if notifier:
            notifier.flush()


def main() -> int:
    args = parse_args()
    settings = load_settings()
    if args.dry_run:
        settings.dry_run = True
    if args.lookback_days:
        settings.lookback_days = args.lookback_days
    setup_logging(settings.log_level, settings.log_file)

    notifier = TelegramNotifier(settings.telegram_bot_token, settings.telegram_chat_id)
    if notifier.enabled:
        attach_telegram_logging(notifier, settings.log_level, tz=settings.timezone)
    else:
        logging.getLogger(__name__).warning(
            "Telegram logging is off: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env"
        )

    if args.telegram_test:
        if not notifier.enabled:
            logging.getLogger(__name__).error("Cannot send Telegram test: token or chat id is empty")
            return 1
        notifier.send_now(test_message())
        logging.getLogger(__name__).info("Telegram test message sent")
        return 0

    if args.re_enrich:
        try:
            updated = ListingPipeline(settings).re_enrich_empty_rows()
            logging.getLogger(__name__).info("Re-enrich done: updated %s rows", updated)
            if notifier:
                notifier.flush()
            return 0
        except Exception:
            logging.getLogger(__name__).exception("Re-enrich failed")
            if notifier:
                notifier.flush()
            return 1

    if args.tg_admins:
        try:
            run_tg_admins(settings)
            if notifier:
                notifier.flush()
            return 0
        except Exception:
            if notifier:
                notifier.flush()
            return 1

    exchanges = [item.strip() for item in args.exchanges.split(",") if item.strip()] or None
    logging.getLogger(__name__).info(
        "Starting collector exchanges=%s lookback=%sd dry_run=%s telegram=%s",
        exchanges or settings.enabled_exchanges,
        settings.lookback_days,
        settings.dry_run,
        "on" if notifier.enabled else "off",
    )

    if args.daemon:
        from apscheduler.schedulers.blocking import BlockingScheduler
        from apscheduler.triggers.cron import CronTrigger

        try:
            run_cycle(settings, exchanges, notifier, parse_admins=not args.skip_tg_admins)
            scheduler = BlockingScheduler(timezone=settings.timezone)
            scheduler.add_job(
                run_cycle,
                CronTrigger.from_crontab(settings.schedule_cron, timezone=settings.timezone),
                args=[settings, exchanges, notifier, not args.skip_tg_admins],
                id="daily-listings",
                max_instances=1,
                coalesce=True,
            )
            logging.getLogger(__name__).info(
                "Scheduler started: %s (%s)", settings.schedule_cron, settings.timezone_name
            )
            notifier.flush()
            try:
                scheduler.start()
            except (KeyboardInterrupt, SystemExit):
                logging.getLogger(__name__).info("Scheduler stopped")
                return 0
            return 0
        except Exception:
            notifier.flush()
            return 1

    try:
        run_cycle(settings, exchanges, notifier, parse_admins=not args.skip_tg_admins)
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
