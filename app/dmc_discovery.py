"""
Discovery helpers for DMC (Sri Lanka) situation-report listings.

Targets the Joomla-powered listing pages under `/index.php?option=com_dmcreports&view=reports`
and extracts PDF links plus metadata (title/date/time) for each category.
"""

from dataclasses import dataclass, asdict
from datetime import datetime
from html.parser import HTMLParser
from typing import Dict, Iterable, List, Optional
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen
import json

BASE_URL = "https://www.dmc.gov.lk"


@dataclass
class ReportCategory:
    slug: str
    report_type_id: int
    item_id: int
    description: str
    base_url: str = BASE_URL


@dataclass
class ReportEntry:
    category: str
    title: str
    date: str
    time_24h: str
    pdf_url: str
    published_at: Optional[str]

    def asdict(self) -> Dict:
        return asdict(self)


REPORT_CATEGORIES: Dict[str, ReportCategory] = {
    "situation": ReportCategory(
        slug="situation",
        report_type_id=1,
        item_id=273,
        description="Situation Reports",
    ),
    "weather": ReportCategory(
        slug="weather",
        report_type_id=2,
        item_id=274,
        description="Weather Reports / Forecasts",
    ),
    "landslide": ReportCategory(
        slug="landslide",
        report_type_id=5,
        item_id=276,
        description="Landslide Warnings",
    ),
    "water_level": ReportCategory(
        slug="water_level",
        report_type_id=6,
        item_id=277,
        description="River Water Level & Flood Warnings",
    ),
}


class _ReportTableParser(HTMLParser):
    """
    Minimal HTML parser tailored to the DMC listing table:
    <table class="mtable ...">
      <tr class="rowdate_X">
        <td>Title</td><td>Date</td><td>Time</td><td><a href="...pdf">Download</a></td>
    """

    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.in_target_table = False
        self.capturing_row = False
        self.in_td = False
        self.current_row: List[str] = []
        self.current_href: Optional[str] = None
        self.rows: List[Dict[str, object]] = []

    def handle_starttag(self, tag: str, attrs: List[tuple]):
        attrs_dict = dict(attrs)
        if tag == "table":
            cls = attrs_dict.get("class", "")
            if "mtable" in cls:
                self.in_target_table = True
        elif tag == "tr" and self.in_target_table:
            cls = attrs_dict.get("class", "")
            if cls.startswith("rowdate"):
                self.capturing_row = True
                self.current_row = []
                self.current_href = None
        elif tag == "td" and self.capturing_row:
            self.in_td = True
            self.current_row.append("")
        elif tag == "a" and self.capturing_row and self.in_td:
            href = attrs_dict.get("href")
            if href and not self.current_href:
                self.current_href = urljoin(self.base_url, href)

    def handle_endtag(self, tag: str):
        if tag == "td" and self.in_td:
            self.in_td = False
        elif tag == "tr" and self.capturing_row:
            if self.current_row:
                row = [cell.strip() for cell in self.current_row]
                self.rows.append({"cells": row, "href": self.current_href})
            self.capturing_row = False
            self.current_row = []
            self.current_href = None
        elif tag == "table" and self.in_target_table:
            self.in_target_table = False

    def handle_data(self, data: str):
        if self.capturing_row and self.in_td and self.current_row:
            self.current_row[-1] += data


def _parse_datetime(date_str: str, time_str: str) -> Optional[str]:
    """
    DMC times are 24h strings like '06:00' and dates '2025-12-05'.
    Normalize to ISO-8601 without timezone (site uses Sri Lanka local time).
    """
    normalized_time = time_str.strip().replace(".", ":")
    normalized_date = date_str.strip()
    try:
        dt = datetime.fromisoformat(f"{normalized_date} {normalized_time}")
        return dt.isoformat()
    except ValueError:
        return None


def parse_report_rows(html: str, base_url: str = BASE_URL) -> List[ReportEntry]:
    parser = _ReportTableParser(base_url)
    parser.feed(html)
    entries: List[ReportEntry] = []
    for row in parser.rows:
        cells = row.get("cells", [])
        if len(cells) < 3:
            continue
        href = row.get("href")
        if not href:
            continue
        title, date_str, time_str = cells[:3]
        entries.append(
            ReportEntry(
                category="",
                title=title,
                date=date_str,
                time_24h=time_str,
                pdf_url=href,
                published_at=_parse_datetime(date_str, time_str),
            )
        )
    return entries


def build_listing_url(category: ReportCategory, limitstart: int = 0, lang: str = "en") -> str:
    query = {
        "option": "com_dmcreports",
        "view": "reports",
        "Itemid": str(category.item_id),
        "report_type_id": str(category.report_type_id),
        "lang": lang,
    }
    if limitstart:
        query["limitstart"] = str(limitstart)
    base = category.base_url.rstrip("/")
    return f"{base}/index.php?{urlencode(query)}"


def fetch_listing(category: ReportCategory, limitstart: int = 0, lang: str = "en") -> str:
    url = build_listing_url(category, limitstart=limitstart, lang=lang)
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; DMC-Scraper/1.0)"})
    with urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def discover_reports(
    category_slug: str,
    limitstart: int = 0,
    lang: str = "en",
) -> List[ReportEntry]:
    category = REPORT_CATEGORIES.get(category_slug)
    if not category:
        raise KeyError(f"Unknown category '{category_slug}'. Valid keys: {list(REPORT_CATEGORIES)}")

    html = fetch_listing(category, limitstart=limitstart, lang=lang)
    entries = parse_report_rows(html, base_url=category.base_url)
    for e in entries:
        e.category = category.slug
    return entries


def filter_new_reports(reports: Iterable[ReportEntry], known_urls: Iterable[str]) -> List[ReportEntry]:
    known_set = set(known_urls)
    return [r for r in reports if r.pdf_url not in known_set]


def demo(category: str, limitstart: int = 0):
    reports = discover_reports(category, limitstart=limitstart)
    print(json.dumps([r.asdict() for r in reports], indent=2))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="DMC Situation Report discovery helper")
    parser.add_argument(
        "category",
        choices=REPORT_CATEGORIES.keys(),
        help="Report category to fetch (situation, weather, landslide, water_level)",
    )
    parser.add_argument(
        "--limitstart",
        type=int,
        default=0,
        help="Pagination offset (0 = first page, 10 = second page, etc.)",
    )
    args = parser.parse_args()
    demo(args.category, limitstart=args.limitstart)
