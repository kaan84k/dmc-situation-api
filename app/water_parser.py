"""
Water level & rainfall parser producing structured JSON via Pydantic.

Accepts normalized text and extracted tables (from pdf_text_extractor).
Targets river basin / station rows with alert/minor/major levels and time-series,
plus rainfall data if available.
"""

import argparse
from typing import List, Optional, Sequence

try:
    from pydantic import BaseModel
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Missing dependency: pydantic. Install with `pip install pydantic`.") from exc


class WaterLevelEntry(BaseModel):
    basin: Optional[str]
    station: Optional[str]
    alert_level: Optional[str]
    minor_level: Optional[str]
    major_level: Optional[str]
    observed: Optional[str]
    observed_at: Optional[str]
    notes: Optional[str] = None


class RainfallEntry(BaseModel):
    station: Optional[str]
    basin: Optional[str]
    rainfall_mm: Optional[str]
    observed_at: Optional[str]


class WaterReport(BaseModel):
    water_levels: List[WaterLevelEntry]
    rainfall: List[RainfallEntry]
    raw_text: str


def _lower(s: Optional[str]) -> str:
    return (s or "").strip().lower()


def _parse_water_table(table: Sequence[Sequence[str]]) -> List[WaterLevelEntry]:
    entries: List[WaterLevelEntry] = []
    if not table:
        return entries
    header = [_lower(c) for c in table[0]]
    # Identify columns by keywords
    def idx(keyword: str):
        for i, h in enumerate(header):
            if keyword in h:
                return i
        return None

    basin_idx = idx("basin")
    station_idx = idx("station")
    alert_idx = idx("alert")
    minor_idx = idx("minor")
    major_idx = idx("major")
    obs_idx = None
    time_idx = None
    for i, h in enumerate(header):
        if "level" in h and obs_idx is None and "alert" not in h and "minor" not in h and "major" not in h:
            obs_idx = i
        if "time" in h or "hrs" in h:
            time_idx = i

    for row in table[1:]:
        entry = WaterLevelEntry(
            basin=row[basin_idx].strip() if basin_idx is not None and len(row) > basin_idx else None,
            station=row[station_idx].strip() if station_idx is not None and len(row) > station_idx else None,
            alert_level=row[alert_idx].strip() if alert_idx is not None and len(row) > alert_idx else None,
            minor_level=row[minor_idx].strip() if minor_idx is not None and len(row) > minor_idx else None,
            major_level=row[major_idx].strip() if major_idx is not None and len(row) > major_idx else None,
            observed=row[obs_idx].strip() if obs_idx is not None and len(row) > obs_idx else None,
            observed_at=row[time_idx].strip() if time_idx is not None and len(row) > time_idx else None,
            notes=None,
        )
        # Skip completely empty rows
        if any([entry.basin, entry.station, entry.alert_level, entry.minor_level, entry.major_level, entry.observed]):
            entries.append(entry)
    return entries


def _parse_rainfall_table(table: Sequence[Sequence[str]]) -> List[RainfallEntry]:
    entries: List[RainfallEntry] = []
    if not table:
        return entries
    header = [_lower(c) for c in table[0]]

    def idx(keyword: str):
        for i, h in enumerate(header):
            if keyword in h:
                return i
        return None

    station_idx = idx("station")
    basin_idx = idx("basin")
    rain_idx = idx("rain")
    time_idx = idx("time")

    for row in table[1:]:
        entry = RainfallEntry(
            station=row[station_idx].strip() if station_idx is not None and len(row) > station_idx else None,
            basin=row[basin_idx].strip() if basin_idx is not None and len(row) > basin_idx else None,
            rainfall_mm=row[rain_idx].strip() if rain_idx is not None and len(row) > rain_idx else None,
            observed_at=row[time_idx].strip() if time_idx is not None and len(row) > time_idx else None,
        )
        if any([entry.station, entry.basin, entry.rainfall_mm]):
            entries.append(entry)
    return entries


def parse_water_report(text: str, tables: Optional[Sequence[Sequence[Sequence[str]]]] = None) -> WaterReport:
    water_levels: List[WaterLevelEntry] = []
    rainfall: List[RainfallEntry] = []
    if tables:
        for table in tables:
            header = [_lower(c) for c in (table[0] if table else [])]
            if any("rain" in h for h in header):
                rainfall.extend(_parse_rainfall_table(table))
            elif any("alert" in h or "basin" in h for h in header):
                water_levels.extend(_parse_water_table(table))
    return WaterReport(water_levels=water_levels, rainfall=rainfall, raw_text=text)


if __name__ == "__main__":
    import json
    parser = argparse.ArgumentParser(description="Parse water level & rainfall tables into structured JSON.")
    parser.add_argument("text_file", help="Path to text file (pre-extracted from PDF)")
    parser.add_argument("--print-schema", action="store_true", help="Print JSON schema and exit")
    args = parser.parse_args()

    if args.print_schema:
        print(WaterReport.schema_json(indent=2))
    else:
        with open(args.text_file, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read()
        model = parse_water_report(txt, tables=None)
        print(json.dumps(model.dict(), indent=2, ensure_ascii=False))
