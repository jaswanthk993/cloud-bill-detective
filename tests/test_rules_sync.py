"""Tests ensuring sql/04_waste_rules.sql and detect_leaks.py stay in sync."""

import re
from pathlib import Path

import detect_leaks

ROOT_DIR = Path(__file__).resolve().parent.parent
SQL_PATH = ROOT_DIR / "sql" / "04_waste_rules.sql"


def _parse_sql_thresholds(sql_text: str) -> dict[str, float]:
    pattern = re.compile(
        r"DECLARE\s+([a-zA-Z0-9_]+)\s+(?:FLOAT64|INT64)\s+DEFAULT\s+([0-9]+(?:\.[0-9]+)?)\s*;",
        re.IGNORECASE,
    )
    return {name: float(value) for name, value in pattern.findall(sql_text)}


def test_sql_and_python_thresholds_in_sync() -> None:
    sql_text = SQL_PATH.read_text(encoding="utf-8")
    sql_thresholds = _parse_sql_thresholds(sql_text)

    assert sql_thresholds["idle_vm_max_cpu_pct"] == detect_leaks.IDLE_VM_MAX_CPU_PCT
    assert int(sql_thresholds["idle_vm_min_days"]) == detect_leaks.IDLE_VM_MIN_DAYS
    assert (
        sql_thresholds["cloud_run_max_requests_per_day"]
        == detect_leaks.CLOUD_RUN_MAX_REQUESTS_PER_DAY
    )
    assert int(sql_thresholds["forgotten_test_min_days"]) == detect_leaks.FORGOTTEN_TEST_MIN_DAYS

    for leak_type in (
        "idle_vm",
        "unattached_disk",
        "cloud_run_min_instances",
        "forgotten_test_cluster",
        "bigquery_full_scan",
    ):
        assert f"'{leak_type}'" in sql_text
