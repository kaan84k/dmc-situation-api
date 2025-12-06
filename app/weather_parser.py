"""
Weather forecast parser producing structured JSON via Pydantic.

Inputs: normalized text (e.g., from pdf_text_extractor).
Outputs: WeatherForecast model with issued_at, valid_for, general forecast, sea forecast, and notes.
"""

import argparse
import re
from typing import Dict, List, Optional, Tuple

try:
    from pydantic import BaseModel
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Missing dependency: pydantic. Install with `pip install pydantic`.") from exc


class WeatherForecast(BaseModel):
    issued_at: Optional[str]
    valid_for: Optional[str]
    general_forecast: Optional[str]
    sea_forecast: Optional[str]
    notes: Optional[str]
    raw_text: str


SECTION_ALIASES: Dict[str, List[str]] = {
    "issued_at": [r"issued\s+at", r"issue[d]?\s+on"],
    "valid_for": [r"valid\s+for", r"valid\s+until"],
    "general_forecast": [
        r"general\s+weather\s+forecast",
        r"weather\s+forecast",
        r"general\s+forecast",
    ],
    "sea_forecast": [r"sea\s+condition", r"sea\s+forecast", r"marine\s+forecast"],
    "notes": [r"remarks", r"note[s]?", r"outlook"],
}


def _normalize_lines(text: str) -> List[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _match_heading(line: str) -> Optional[Tuple[str, str]]:
    for key, patterns in SECTION_ALIASES.items():
        for pat in patterns:
            if re.search(pat, line, flags=re.IGNORECASE):
                return key, line
    return None


def _extract_sections(lines: List[str]) -> Dict[str, List[str]]:
    sections: Dict[str, List[str]] = {k: [] for k in SECTION_ALIASES}
    current: Optional[str] = None
    for line in lines:
        heading = _match_heading(line)
        if heading:
            current = heading[0]
            continue
        if current:
            sections[current].append(line)
    return sections


def _first_sentence(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    # Keep first sentence-ish as summary; otherwise return full.
    m = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)
    return m[0] if m else text


def parse_weather_forecast(text: str) -> WeatherForecast:
    lines = _normalize_lines(text)
    sections = _extract_sections(lines)

    issued_at = _first_sentence(" ".join(sections.get("issued_at", [])).strip()) or None
    valid_for = _first_sentence(" ".join(sections.get("valid_for", [])).strip()) or None
    general = "\n".join(sections.get("general_forecast", [])).strip() or None
    sea = "\n".join(sections.get("sea_forecast", [])).strip() or None
    notes = "\n".join(sections.get("notes", [])).strip() or None

    return WeatherForecast(
        issued_at=issued_at,
        valid_for=valid_for,
        general_forecast=general,
        sea_forecast=sea,
        notes=notes,
        raw_text=text,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Parse weather forecast text into structured JSON.")
    parser.add_argument("text_file", help="Path to text file (pre-extracted from PDF)")
    parser.add_argument("--print-schema", action="store_true", help="Print JSON schema and exit")
    args = parser.parse_args()

    if args.print_schema:
        print(WeatherForecast.schema_json(indent=2))
    else:
        with open(args.text_file, "r", encoding="utf-8", errors="ignore") as f:
            txt = f.read()
        model = parse_weather_forecast(txt)
        print(model.json(indent=2, ensure_ascii=False))
