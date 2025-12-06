"""
Integration script: discover reports + dedup via ingest_log.

For each category, fetches the listing, filters out URLs already in the
ingest log, and records newly seen PDFs with status (default: discovered).
"""

import argparse
from typing import List

from app.dmc_discovery import REPORT_CATEGORIES, discover_reports
from app.ingest_log import init_db, list_unseen, upsert_pdf


def process_category(category: str, db_path: str, limitstart: int, status: str) -> None:
    reports = discover_reports(category, limitstart=limitstart)
    urls = [r.pdf_url for r in reports]
    unseen = set(list_unseen(urls, db_path=db_path))
    if not unseen:
        print(f"[{category}] No new PDFs (limitstart={limitstart})")
        return
    for r in reports:
        if r.pdf_url not in unseen:
            continue
        upsert_pdf(r.pdf_url, checksum=None, ingest_status=status, db_path=db_path)
    print(f"[{category}] Added {len(unseen)} new PDFs; status='{status}' (limitstart={limitstart})")


def main():
    parser = argparse.ArgumentParser(description="Discover DMC reports and dedup into ingest log")
    parser.add_argument(
        "--categories",
        nargs="+",
        default=list(REPORT_CATEGORIES.keys()),
        help=f"Categories to fetch (default: all) from {list(REPORT_CATEGORIES.keys())}",
    )
    parser.add_argument("--db-path", default="ingest_log.db", help="Path to SQLite DB (default: ingest_log.db)")
    parser.add_argument("--limitstart", type=int, default=0, help="Pagination offset (default: 0)")
    parser.add_argument("--status", default="discovered", help="ingest_status value to set for new PDFs")
    args = parser.parse_args()

    init_db(db_path=args.db_path)

    for category in args.categories:
        if category not in REPORT_CATEGORIES:
            print(f"[{category}] Skipped: unknown category. Valid: {list(REPORT_CATEGORIES.keys())}")
            continue
        process_category(category, db_path=args.db_path, limitstart=args.limitstart, status=args.status)


if __name__ == "__main__":
    main()
