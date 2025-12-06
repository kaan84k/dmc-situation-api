"""
Regex-based classification of DMC PDFs into report types.

Categories: weather, landslide, water_level.
Scoring: counts matched signatures per category; picks highest count.
Outputs best match and confidence (best_count / total_counts or 1.0 if single hit).
"""

import argparse
import logging
import re
from dataclasses import dataclass
from typing import Dict, List, Tuple

logger = logging.getLogger("pdf_classifier")


# Signature patterns per category (case-insensitive).
SIGNATURES: Dict[str, List[re.Pattern]] = {
    "weather": [
        re.compile(r"weather\s+(report|forecast)", re.IGNORECASE),
        re.compile(r"met[e]?orology", re.IGNORECASE),
        re.compile(r"lightning\s+advisory", re.IGNORECASE),
        re.compile(r"advisory", re.IGNORECASE),
        re.compile(r"cyclone|cyclonic|storm|depression", re.IGNORECASE),
        re.compile(r"வானிலை", re.IGNORECASE),
        re.compile(r"புயல்", re.IGNORECASE),
        re.compile(r"ஆலோசன", re.IGNORECASE),  # advisory (Tamil stem)
        re.compile(r"காற்றழுத்த|தாழமுக்", re.IGNORECASE),  # low pressure/depression stem
    ],
    "landslide": [
        re.compile(r"landslide\s+(warning|early\s+warning)", re.IGNORECASE),
        re.compile(r"nbro", re.IGNORECASE),
        re.compile(r"slope\s+failure", re.IGNORECASE),
        re.compile(r"மண்\s*சரிவு|நிலச்சரிவு", re.IGNORECASE),
    ],
    "water_level": [
        re.compile(r"water\s+level", re.IGNORECASE),
        re.compile(r"flood\s+warning", re.IGNORECASE),
        re.compile(r"river\s+gauge", re.IGNORECASE),
        re.compile(r"rainfall", re.IGNORECASE),
        re.compile(r"water\s+level\s+&\s+rainfall", re.IGNORECASE),
        re.compile(r"நீர்மட்டம்|நீர்\s*நிலை|வெள்ள", re.IGNORECASE),
        re.compile(r"மழை", re.IGNORECASE),
    ],
}


@dataclass
class ClassificationResult:
    category: str
    confidence: float
    counts: Dict[str, int]


def classify_text(text: str) -> ClassificationResult:
    counts: Dict[str, int] = {}
    for cat, patterns in SIGNATURES.items():
        counts[cat] = sum(1 for p in patterns if p.search(text))

    best_cat, best_count = max(counts.items(), key=lambda kv: kv[1])
    total_hits = sum(counts.values())
    confidence = best_count / total_hits if total_hits else 0.0

    logger.info("classification counts=%s best=%s score=%s", counts, best_cat, confidence)

    return ClassificationResult(category=best_cat, confidence=confidence, counts=counts)


def main():
    parser = argparse.ArgumentParser(description="Classify report text into weather/landslide/water_level")
    parser.add_argument("text_file", help="Path to text file (pre-extracted PDF text)")
    parser.add_argument("--log-level", default="INFO", help="Logging level (default: INFO)")
    args = parser.parse_args()

    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO))

    with open(args.text_file, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    result = classify_text(text)
    print(result)


if __name__ == "__main__":
    main()
