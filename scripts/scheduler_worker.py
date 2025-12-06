"""
Scheduled scraper worker using APScheduler.

Polls DMC listings every 15 minutes for all categories and records new URLs
into the ingest log with status 'discovered'. Exceptions are logged and do not
crash the scheduler.
"""

import os
from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler

from app.dmc_discovery import REPORT_CATEGORIES, discover_reports
from app.ingest_log import init_db, list_unseen, upsert_pdf
from app.notifier import notify_exception
from app.logging_utils import setup_logging
from app.metrics import inc, snapshot

logger = setup_logging()


def poll_once():
    init_db()
    metrics = {"new": 0, "categories": {}}
    webhook = os.getenv("SCRAPE_WEBHOOK_URL")
    for category in REPORT_CATEGORIES.keys():
        try:
            reports = discover_reports(category)
            urls = [r.pdf_url for r in reports]
            unseen = set(list_unseen(urls))
            metrics["categories"][category] = len(unseen)
            for r in reports:
                if r.pdf_url not in unseen:
                    continue
                upsert_pdf(r.pdf_url, checksum=None, ingest_status="discovered")
                metrics["new"] += 1
                inc(f"ingest.success.{category}")
            logger.info("poll %s: %d new PDFs", category, len(unseen))
        except Exception as exc:  # keep scheduler alive
            logger.error("poll failed for %s: %s", category, exc)
            inc(f"ingest.fail.{category}")
            if webhook:
                try:
                    notify_exception(
                        webhook,
                        title=f"Scrape failure: {category}",
                        err=exc,
                        context={"category": category},
                    )
                except Exception as notify_exc:
                    logger.error("failed to send webhook: %s", notify_exc)
    logger.info("poll summary: %s metrics=%s", metrics, snapshot())
    return metrics


def main():
    scheduler = BlockingScheduler()
    scheduler.add_job(poll_once, "interval", minutes=15, next_run_time=datetime.now())
    try:
        logger.info("Starting scheduler (every 15 minutes)...")
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")


if __name__ == "__main__":
    main()
