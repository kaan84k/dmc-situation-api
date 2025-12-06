"""
Landslide Early Warning parser producing structured JSON via Pydantic.

Accepts normalized text (from pdf_text_extractor) and optional extracted tables.
Extracts message_id, update_number, validity window, district-level warnings,
and special notes.
"""

import argparse
import re
from typing import List, Optional, Sequence

try:
    from pydantic import BaseModel
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Missing dependency: pydantic. Install with `pip install pydantic`.") from exc


class DistrictWarning(BaseModel):
    district: str
    ds_divisions: str
    level: Optional[int]
    notes: Optional[str] = None


class LandslideWarning(BaseModel):
    message_id: Optional[str]
    update_number: Optional[str]
    valid_from: Optional[str]
    valid_to: Optional[str]
    districts: List[DistrictWarning]
    special_notes: Optional[str]
    raw_text: str


def _normalize_lines(text: str) -> List[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _extract_message_id(lines: List[str]) -> Optional[str]:
    for ln in lines:
        m = re.search(r"(LEWM[^\s]*)", ln, flags=re.IGNORECASE)
        if m:
            return m.group(1)
        m = re.search(r"Landslide\s+Early\s+Warning[^\s]*", ln, flags=re.IGNORECASE)
        if m:
            return m.group(0)
    return None


def _extract_update_number(text: str) -> Optional[str]:
    m = re.search(r"update\s*(no\.?|number)?\s*[:\-]?\s*(\d+)", text, flags=re.IGNORECASE)
    return m.group(2) if m else None


def _extract_validity(text: str):
    m = re.search(r"valid\s+from\s+([^\n]+?)\s+to\s+([^\n]+)", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    m = re.search(r"valid\s+until\s+([^\n]+)", text, flags=re.IGNORECASE)
    if m:
        return None, m.group(1).strip()
    return None, None


def _parse_level(val: str) -> Optional[int]:
    m = re.search(r"(\d)", val)
    return int(m.group(1)) if m else None


def _parse_tables(tables: Optional[Sequence[Sequence[Sequence[str]]]]) -> List[DistrictWarning]:
    warnings: List[DistrictWarning] = []
    if not tables:
        return warnings
    for table in tables:
        if not table:
            continue
        header = [h.strip().lower() for h in table[0] if h is not None]
        if not (any("district" in h for h in header) and any("level" in h for h in header)):
            continue
        # try to map columns
        try:
            dist_idx = next(i for i, h in enumerate(header) if "district" in h)
            level_idx = next(i for i, h in enumerate(header) if "level" in h)
        except StopIteration:
            continue
        dsd_idx = None
        for i, h in enumerate(header):
            if "dsd" in h or "division" in h or "ds" in h:
                dsd_idx = i
                break
        for row in table[1:]:
            if not row or len(row) <= max(dist_idx, level_idx):
                continue
            district = str(row[dist_idx]).strip() if row[dist_idx] is not None else ""
            if not district:
                continue
            level_raw = str(row[level_idx]) if row[level_idx] is not None else ""
            level = _parse_level(level_raw)
            ds_divisions = ""
            if dsd_idx is not None and len(row) > dsd_idx:
                ds_divisions = str(row[dsd_idx]).strip()
            warnings.append(
                DistrictWarning(
                    district=district,
                    ds_divisions=ds_divisions,
                    level=level,
                    notes=None,
                )
            )
    return warnings


def _extract_special_notes(text: str) -> Optional[str]:
    # Look for a heading like "Special Notes" or "Remarks"
    m = re.search(r"(Special\s+Notes|Remarks|Note[s]?)[:\-]?\s*(.+)", text, flags=re.IGNORECASE | re.DOTALL)
    if m:
        return m.group(2).strip()
    return None


def parse_landslide_warning(text: str, tables: Optional[Sequence[Sequence[Sequence[str]]]] = None) -> LandslideWarning:
    lines = _normalize_lines(text)
    message_id = _extract_message_id(lines)
    update_number = _extract_update_number(text)
    valid_from, valid_to = _extract_validity(text)
    districts = _parse_tables(tables)
    special_notes = _extract_special_notes(text)

    return LandslideWarning(
        message_id=message_id,
        update_number=update_number,
        valid_from=valid_from,
        valid_to=valid_to,
        districts=districts,
        special_notes=special_notes,
        raw_text=text,
    )


if __name__ == "__main__":
    import json
    parser = argparse.ArgumentParser(description="Parse landslide early warning into structured JSON.")
    parser.add_argument("text_file", help="Path to text file (pre-extracted from PDF)")
    parser.add_argument("--print-schema", action="store_true", help="Print JSON schema and exit")
    args = parser.parse_args()

    if args.print_schema:
        print(LandslideWarning.schema_json(indent=2))
    else:
        with open(args.text_file, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read()
        model = parse_landslide_warning(txt)
        print(json.dumps(model.dict(), indent=2, ensure_ascii=False))
