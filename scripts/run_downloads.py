"""
Worker script: download PDFs from the ingest log with retries, timeout, and checksum.

Flow:
1) Load URLs with a given status (default: discovered).
2) Download asynchronously with 30s timeout, 3 retries.
3) Validate MIME/signature as PDF, compute SHA256.
4) Update ingest_log status to downloaded on success, failed on error.
"""

import argparse
import asyncio
import os
from typing import List

from app.ingest_log import init_db, list_by_status, upsert_pdf
from app.pdf_downloader import download_pdf, DownloadResult


async def worker(url: str, dest_dir: str, timeout: int, retries: int, success_status: str, failure_status: str):
    result: DownloadResult = await download_pdf(url, dest_dir=dest_dir, timeout_seconds=timeout, retries=retries)
    if result.status == "ok":
        upsert_pdf(result.url, checksum=result.checksum, ingest_status=success_status)
    else:
        upsert_pdf(result.url, checksum=None, ingest_status=failure_status)
    return result


async def main_async(args):
    init_db(db_path=args.db_path)

    urls: List[str] = list_by_status(args.filter_status, db_path=args.db_path)
    if args.limit:
        urls = urls[: args.limit]
    if not urls:
        print(f"No URLs with status='{args.filter_status}' to download.")
        return

    print(f"Downloading {len(urls)} PDFs to {args.dest_dir} (timeout={args.timeout}s, retries={args.retries})")

    # Simple bounded concurrency
    sem = asyncio.Semaphore(args.concurrency)
    results: List[DownloadResult] = []

    async def sem_worker(u: str):
        async with sem:
            return await worker(u, args.dest_dir, args.timeout, args.retries, args.success_status, args.failure_status)

    tasks = [asyncio.create_task(sem_worker(u)) for u in urls]
    for t in asyncio.as_completed(tasks):
        res = await t
        results.append(res)
        if res.status == "ok":
            print(f"[ok] {res.url} -> {res.path} sha256={res.checksum}")
        else:
            print(f"[fail] {res.url} err={res.error}")

    ok_count = sum(1 for r in results if r.status == "ok")
    print(f"Done. ok={ok_count}, failed={len(results) - ok_count}")


def main():
    parser = argparse.ArgumentParser(description="High-reliability PDF downloader with dedup update")
    parser.add_argument("--db-path", default="ingest_log.db", help="Path to ingest log DB")
    parser.add_argument("--filter-status", default="discovered", help="Status to filter for download (default: discovered)")
    parser.add_argument("--success-status", default="downloaded", help="Status to set on success (default: downloaded)")
    parser.add_argument("--failure-status", default="failed", help="Status to set on failure (default: failed)")
    parser.add_argument("--dest-dir", default="downloads", help="Directory to store PDFs")
    parser.add_argument("--timeout", type=int, default=30, help="Per-request timeout seconds")
    parser.add_argument("--retries", type=int, default=3, help="Retry attempts per URL")
    parser.add_argument("--concurrency", type=int, default=4, help="Number of concurrent downloads")
    parser.add_argument("--limit", type=int, help="Max URLs to process (optional)")
    args = parser.parse_args()

    os.makedirs(args.dest_dir, exist_ok=True)
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
