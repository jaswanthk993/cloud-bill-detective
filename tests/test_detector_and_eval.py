"""Tests for leak detection, scoring (F2), and report format (F3)."""

from pathlib import Path

from detect_leaks import detect_leaks, format_report
from evals.score import evaluate
from generate_billing_data import generate_dataset


def test_eval_recall_100_and_zero_false_alarms(tmp_path: Path) -> None:
    generate_dataset(out_dir=tmp_path, seed=42, days=90)
    result = evaluate(data_dir=tmp_path, fx_inr_per_usd=85.0)

    assert result["expected_count"] == 5
    assert result["detected_count"] == 5
    assert result["recall_pct"] == 100.0
    assert result["precision_pct"] == 100.0
    assert result["false_positives"] == []
    assert result["false_negatives"] == []


def test_report_has_inr_and_fix(tmp_path: Path) -> None:
    generate_dataset(out_dir=tmp_path, seed=42, days=90)
    fx_rate = 85.0
    leaks = detect_leaks(data_dir=tmp_path, fx_inr_per_usd=fx_rate)
    report = format_report(leaks, fx_inr_per_usd=fx_rate)

    assert len(leaks) == 5
    assert "FX Rate: 1 USD = 85.00 INR" in report
    assert report.strip().endswith("Review before running.")

    for leak in leaks:
        assert leak["resource_id"] in report
        assert leak["leak_type"] in report
        assert f"${leak['monthly_usd']:,.2f}" in report
        assert f"INR {leak['monthly_inr']:,.2f}" in report
        assert leak["reason"] in report
        assert leak["fix_command"] in report
        assert round(leak["monthly_usd"] * fx_rate, 2) == leak["monthly_inr"]
