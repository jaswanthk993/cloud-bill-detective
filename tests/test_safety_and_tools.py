"""Tests for read-only SQL guards (F7), input validation, and offline tool behavior."""

from pathlib import Path

import pytest

from agents.bill_detective.tools import (
    MAX_ROWS,
    enforce_row_limit,
    explain_spike,
    get_forecast,
    get_top_leaks,
    is_safe_select,
    run_readonly_query,
    validate_date,
    validate_service,
)
from generate_billing_data import generate_dataset


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM billing",
        "select resource_id, monthly_usd from leaks;",
        "WITH agg AS (SELECT service, SUM(cost_usd) AS c FROM billing GROUP BY service) SELECT * FROM agg",
        "(SELECT resource_id FROM leaks)",
    ],
)
def test_is_safe_select_allows_readonly(sql: str) -> None:
    assert is_safe_select(sql) is True


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "   ",
        "DELETE FROM billing WHERE 1=1",
        "INSERT INTO leaks VALUES ('x', 'y', 1.0)",
        "UPDATE billing SET cost_usd = 0",
        "MERGE INTO leaks USING billing ON FALSE WHEN NOT MATCHED THEN DELETE",
        "DROP TABLE billing",
        "CREATE TABLE evil (id INT64)",
        "ALTER TABLE billing ADD COLUMN x STRING",
        "TRUNCATE TABLE billing",
        "GRANT SELECT ON billing TO user",
        "EXECUTE IMMEDIATE 'DROP TABLE billing'",
        "CALL some_proc()",
        "SELECT * FROM billing; DROP TABLE billing",
        "SELECT * FROM billing -- comment",
        "SELECT /* comment */ * FROM billing",
        "SELECTOR FROM billing",
    ],
)
def test_is_safe_select_blocks_writes_and_unsafe(sql: str) -> None:
    assert is_safe_select(sql) is False


def test_run_readonly_query_blocks_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_ID", "demo-project")
    result = run_readonly_query("DELETE FROM billing")
    assert result["status"] == "blocked"
    assert result["rows"] == []


def test_enforce_row_limit_caps_at_200() -> None:
    wrapped = enforce_row_limit("SELECT resource_id FROM leaks;", max_rows=500)
    assert wrapped.endswith(f"LIMIT {MAX_ROWS}")
    assert MAX_ROWS == 200


def test_input_validators() -> None:
    assert validate_service("Compute Engine") == "Compute Engine"
    assert validate_date("2026-11-21") == "2026-11-21"

    with pytest.raises(ValueError):
        validate_service("BigQuery; DROP TABLE billing")

    with pytest.raises(ValueError):
        validate_date("2026-13-45")

    with pytest.raises(ValueError):
        validate_date("2026-11-21' OR '1'='1")


def test_offline_tools_return_evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    generate_dataset(out_dir=tmp_path, seed=42, days=90)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OFFLINE_MODE", "1")
    monkeypatch.setenv("FX_INR_PER_USD", "85.0")

    spike = explain_spike()
    assert spike["source"] == "offline_csv"
    assert spike["spikes"]
    assert spike["spikes"][0]["service"] == "BigQuery"
    assert spike["spikes"][0]["top_resources"][0]["resource_id"] == "bq-unpartitioned-events-scan"

    forecast = get_forecast()
    assert forecast["source"] == "offline_trailing_projection"
    services = {item["service"] for item in forecast["forecasts"]}
    assert {"BigQuery", "Compute Engine", "Cloud Run", "Kubernetes Engine", "Cloud SQL", "Cloud Storage"} <= services

    top_leaks = get_top_leaks(limit=5)
    assert top_leaks["source"] == "offline_csv"
    assert len(top_leaks["leaks"]) == 5
    assert top_leaks["footer"] == "Review before running."
    assert all("fix_command" in item for item in top_leaks["leaks"])
