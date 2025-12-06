"""
Optional ML-based fallback classifier (zero-shot) that must not block ingestion.

Dependency (optional): transformers
Model (default): facebook/bart-large-mnli (will download if not cached).
If dependency/model is unavailable, classify_text_ml() returns a skipped result.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional
import logging

logger = logging.getLogger("ml_classifier")


@dataclass
class MLClassificationResult:
    category: Optional[str]
    scores: Dict[str, float]
    skipped: bool
    reason: Optional[str] = None


def classify_text_ml(
    text: str,
    labels: Optional[List[str]] = None,
    model_name: str = "facebook/bart-large-mnli",
) -> MLClassificationResult:
    labels = labels or ["weather", "landslide", "water_level"]
    try:
        from transformers import pipeline  # type: ignore
    except Exception as exc:  # missing dependency
        return MLClassificationResult(category=None, scores={}, skipped=True, reason=str(exc))

    try:
        clf = pipeline("zero-shot-classification", model=model_name)
        result = clf(text, candidate_labels=labels, multi_label=False)
        # result["labels"] is ordered by score desc
        scores = dict(zip(result["labels"], result["scores"]))
        category = result["labels"][0] if result["labels"] else None
        logger.info("ml_classification scores=%s best=%s", scores, category)
        return MLClassificationResult(category=category, scores=scores, skipped=False, reason=None)
    except Exception as exc:  # model load or inference error
        return MLClassificationResult(category=None, scores={}, skipped=True, reason=str(exc))


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Optional ML fallback classifier (zero-shot).")
    parser.add_argument("text_file", help="Path to text file with extracted text")
    parser.add_argument("--model", default="facebook/bart-large-mnli", help="Model name (default: bart mnli)")
    args = parser.parse_args()

    with open(args.text_file, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()

    res = classify_text_ml(text, model_name=args.model)
    print(json.dumps(res.__dict__, indent=2))
