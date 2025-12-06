"""
Multi-source scraper with fallback ordering, retries, and alert hook.

Designed to try the primary DMC listings first, then configurable backup
PDF sources (e.g., NBRO, Met Dept, Irrigation Dept).
"""

from dataclasses import dataclass
import logging
import re
import time
from typing import Callable, Iterable, List, Optional, Tuple
from urllib.request import Request, urlopen
from urllib.parse import urljoin
from urllib.error import URLError, HTTPError

from dmc_discovery import ReportEntry, discover_reports

logger = logging.getLogger("multi_source_scraper")


FetchFn = Callable[[str, int], List[ReportEntry]]


@dataclass
class SourceConfig:
    name: str
    fetch_fn: FetchFn
    priority: int = 0
    max_attempts: int = 3
    base_backoff_seconds: float = 1.0


def _http_get(url: str, user_agent: str = "Mozilla/5.0 (compatible; DMC-Scraper/1.0)") -> str:
    req = Request(url, headers={"User-Agent": user_agent})
    with urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def make_generic_pdf_fetcher(page_url: str) -> FetchFn:
    """
    Build a fetcher that scrapes any PDF links on a given page.
    Useful for backup sources that do not expose structured listings.
    """

    def _fetch(category_slug: str, limitstart: int = 0) -> List[ReportEntry]:
        html = _http_get(page_url)
        links = re.findall(r'href=["\\\']([^"\\\']+\\.pdf[^"\\\']*)', html, flags=re.IGNORECASE)
        seen = set()
        entries: List[ReportEntry] = []
        for href in links:
            abs_url = urljoin(page_url, href)
            if abs_url in seen:
                continue
            seen.add(abs_url)
            title = abs_url.rsplit("/", 1)[-1]
            entries.append(
                ReportEntry(
                    category=category_slug,
                    title=title,
                    date="",
                    time_24h="",
                    pdf_url=abs_url,
                    published_at=None,
                )
            )
        return entries

    return _fetch


def make_dmc_fetcher() -> FetchFn:
    return lambda category_slug, limitstart=0: discover_reports(category_slug, limitstart=limitstart)


class MultiSourceScraper:
    def __init__(
        self,
        sources: Iterable[SourceConfig],
        alert_hook: Optional[Callable[[str, Exception], None]] = None,
        logger_obj: Optional[logging.Logger] = None,
    ):
        self.sources = sorted(list(sources), key=lambda s: s.priority)
        self.alert_hook = alert_hook
        self.logger = logger_obj or logger

    def fetch_reports(self, category_slug: str, limitstart: int = 0) -> Tuple[str, List[ReportEntry]]:
        last_exc: Optional[Exception] = None
        for source in self.sources:
            backoff = source.base_backoff_seconds
            for attempt in range(1, source.max_attempts + 1):
                try:
                    self.logger.info("Fetching from %s (attempt %d/%d)", source.name, attempt, source.max_attempts)
                    entries = source.fetch_fn(category_slug, limitstart=limitstart)
                    if entries:
                        self.logger.info("Source %s succeeded with %d entries", source.name, len(entries))
                        return source.name, entries
                    self.logger.warning("Source %s returned no entries; moving on", source.name)
                    break
                except (HTTPError, URLError, Exception) as exc:  # broad catch to continue fallbacks
                    last_exc = exc
                    self.logger.warning(
                        "Source %s failed attempt %d/%d: %s",
                        source.name,
                        attempt,
                        source.max_attempts,
                        exc,
                    )
                    if attempt >= source.max_attempts:
                        self.logger.error("Source %s exhausted attempts", source.name)
                        if self.alert_hook:
                            self.alert_hook(source.name, exc)
                        break
                    time.sleep(backoff)
                    backoff *= 2
        raise RuntimeError(f"All sources failed for category '{category_slug}'") from last_exc


def default_sources(
    met_backup_url: Optional[str] = None,
    nbro_backup_url: Optional[str] = None,
    irrigation_backup_url: Optional[str] = None,
) -> List[SourceConfig]:
    """
    Provide a default priority-ordered source list.
    - 0: Primary DMC listing (structured)
    - 1+: Generic PDF scrapes for backups (Met Dept, NBRO, Irrigation) if URLs are supplied.
    """
    sources: List[SourceConfig] = [
        SourceConfig(name="DMC", fetch_fn=make_dmc_fetcher(), priority=0),
    ]
    next_priority = 1
    if met_backup_url:
        sources.append(
            SourceConfig(
                name="MetDept",
                fetch_fn=make_generic_pdf_fetcher(met_backup_url),
                priority=next_priority,
            )
        )
        next_priority += 1
    if nbro_backup_url:
        sources.append(
            SourceConfig(
                name="NBRO",
                fetch_fn=make_generic_pdf_fetcher(nbro_backup_url),
                priority=next_priority,
            )
        )
        next_priority += 1
    if irrigation_backup_url:
        sources.append(
            SourceConfig(
                name="IrrigationDept",
                fetch_fn=make_generic_pdf_fetcher(irrigation_backup_url),
                priority=next_priority,
            )
        )
    return sources


def alert_logger(source_name: str, exc: Exception) -> None:
    logger.error("ALERT: source %s failed after retries: %s", source_name, exc)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    scraper = MultiSourceScraper(default_sources(), alert_hook=alert_logger)
    src, items = scraper.fetch_reports("situation")
    print(f"Fetched from {src}: {len(items)} entries")
