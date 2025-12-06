"""
PDF text extraction with header/footer stripping and table retention.

Dependencies:
- pdfplumber (pip install pdfplumber)

Heuristics:
- Identify repeated header/footer lines by counting first/last lines across pages.
- Remove those lines when producing normalized text.
- Tables are extracted per page to support downstream parsing (e.g., water levels).
"""

from collections import Counter
from dataclasses import dataclass
from typing import List, Optional

try:
    import pdfplumber
except ImportError as exc:  # pragma: no cover - dependency hint
    raise SystemExit("Missing dependency: pdfplumber. Install with `pip install pdfplumber`.") from exc


@dataclass
class TableBlock:
    page: int
    rows: List[List[Optional[str]]]


@dataclass
class ExtractionResult:
    text: str
    tables: List[TableBlock]


def _normalize_whitespace(lines: List[str]) -> List[str]:
    normalized = []
    for line in lines:
        cleaned = " ".join(line.split())
        if cleaned or (normalized and normalized[-1] != ""):
            normalized.append(cleaned)
        elif not cleaned and (not normalized or normalized[-1] != ""):
            normalized.append("")
    return normalized


def _find_repeated(lines_per_page: List[List[str]], k: int = 3, min_repeats: int = 2):
    header_counter: Counter[str] = Counter()
    footer_counter: Counter[str] = Counter()
    for lines in lines_per_page:
        if not lines:
            continue
        header_counter.update(lines[:k])
        footer_counter.update(lines[-k:])
    header_candidates = {line for line, count in header_counter.items() if count >= min_repeats}
    footer_candidates = {line for line, count in footer_counter.items() if count >= min_repeats}
    return header_candidates, footer_candidates


def extract_pdf(
    path: str,
    remove_headers: bool = True,
    remove_footers: bool = True,
    header_footer_window: int = 3,
    min_repeats: int = 2,
) -> ExtractionResult:
    with pdfplumber.open(path) as pdf:
        raw_lines_per_page: List[List[str]] = []
        for page in pdf.pages:
            text = page.extract_text() or ""
            lines = [ln.strip() for ln in text.splitlines() if ln.strip() != ""]
            raw_lines_per_page.append(lines)

        header_candidates, footer_candidates = _find_repeated(
            raw_lines_per_page, k=header_footer_window, min_repeats=min_repeats
        )

        cleaned_pages: List[str] = []
        table_blocks: List[TableBlock] = []

        for idx, page in enumerate(pdf.pages):
            lines = raw_lines_per_page[idx]
            filtered: List[str] = []
            for line in lines:
                if remove_headers and line in header_candidates:
                    continue
                if remove_footers and line in footer_candidates:
                    continue
                filtered.append(line)

            normalized_lines = _normalize_whitespace(filtered)
            cleaned_pages.append("\n".join(normalized_lines))

            tables = page.extract_tables(
                table_settings={
                    "snap_tolerance": 3,
                    "join_tolerance": 3,
                    "edge_min_length": 3,
                    "min_words_vertical": 1,
                    "min_words_horizontal": 1,
                }
            )
            for t in tables or []:
                table_blocks.append(TableBlock(page=idx + 1, rows=t))

    full_text = "\n\n".join(p for p in cleaned_pages if p.strip())
    return ExtractionResult(text=full_text, tables=table_blocks)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Extract text and tables from PDF with header/footer stripping.")
    parser.add_argument("path", help="Path to PDF file")
    parser.add_argument("--keep-headers", action="store_true", help="Do not remove repeated headers")
    parser.add_argument("--keep-footers", action="store_true", help="Do not remove repeated footers")
    parser.add_argument("--print-tables", action="store_true", help="Print extracted tables as JSON")
    args = parser.parse_args()

    result = extract_pdf(
        args.path,
        remove_headers=not args.keep_headers,
        remove_footers=not args.keep_footers,
    )
    print(result.text)
    if args.print_tables:
        print("\n--- TABLES ---")
        print(json.dumps([{"page": t.page, "rows": t.rows} for t in result.tables], indent=2))
