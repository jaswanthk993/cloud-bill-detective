"""Score offline leak detection against planted leaks in leaks.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from detect_leaks import DEFAULT_FX_INR_PER_USD, detect_leaks  # noqa: E402


def evaluate(data_dir: Path, fx_inr_per_usd: float = DEFAULT_FX_INR_PER_USD) -> dict:
    """Compare detected leaks against data_dir/leaks.json."""
    answer_key = json.loads((data_dir / "leaks.json").read_text(encoding="utf-8"))
    expected = {(item["resource_id"], item["leak_type"]) for item in answer_key["planted_leaks"]}

    detected_items = detect_leaks(data_dir=data_dir, fx_inr_per_usd=fx_inr_per_usd)
    predicted = {(item["resource_id"], item["leak_type"]) for item in detected_items}

    true_positives = sorted(expected & predicted)
    false_positives = sorted(predicted - expected)
    false_negatives = sorted(expected - predicted)

    recall = len(true_positives) / len(expected) if expected else 1.0
    precision = len(true_positives) / len(predicted) if predicted else 1.0

    return {
        "expected_count": len(expected),
        "detected_count": len(predicted),
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "recall_pct": round(recall * 100.0, 2),
        "precision_pct": round(precision * 100.0, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Score Cloud Bill Detective against leaks.json.")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="Directory with billing/resources/leaks.json")
    parser.add_argument("--fx", type=float, default=DEFAULT_FX_INR_PER_USD, help="INR per USD rate")
    args = parser.parse_args()

    result = evaluate(data_dir=args.data_dir, fx_inr_per_usd=args.fx)
    print(f"Expected leaks: {result['expected_count']}")
    print(f"Detected leaks: {result['detected_count']}")
    print(f"Recall: {result['recall_pct']:.1f}%")
    print(f"Precision: {result['precision_pct']:.1f}%")
    print(f"False alarms: {len(result['false_positives'])}")

    if result["false_negatives"]:
        print(f"Missed leaks: {result['false_negatives']}")
    if result["false_positives"]:
        print(f"False positive leaks: {result['false_positives']}")

    passed = result["recall_pct"] == 100.0 and len(result["false_positives"]) == 0
    print("PASS: 100% recall with zero false alarms." if passed else "FAIL: detection mismatch.")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
