"""Read-only tools and SQL safety guards for Cloud Bill Detective agents."""

from __future__ import annotations

import csv
import os
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from detect_leaks import DEFAULT_FX_INR_PER_USD, build_fix_command, detect_leaks  # noqa: E402

MAX_ROWS = 200
SERVICE_RE = re.compile(r"^[A-Za-z0-9 _-]{1,64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
FORBIDDEN_SQL_RE = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|MERGE|DROP|CREATE|ALTER|TRUNCATE|"
    r"GRANT|REVOKE|EXECUTE|EXEC|CALL|REPLACE|LOAD|EXPORT|COPY|"
    r"SET|DECLARE|BEGIN|COMMIT|ROLLBACK|ATTACH|DETACH|UPSERT|PRAGMA"
    r")\b",
    re.IGNORECASE,
)


def get_fx_rate() -> float:
    """Return configured INR per USD exchange rate."""
    raw = os.getenv("FX_INR_PER_USD", str(DEFAULT_FX_INR_PER_USD))
    try:
        rate = float(raw)
        return rate if rate > 0 else DEFAULT_FX_INR_PER_USD
    except ValueError:
        return DEFAULT_FX_INR_PER_USD


def _get_bq_config() -> tuple[str, str] | None:
    """Return (project_id, dataset) when live BigQuery should be queried."""
    if os.getenv("OFFLINE_MODE", "").strip() == "1":
        return None
    project_id = os.getenv("PROJECT_ID", "").strip()
    if not project_id or project_id == "your-gcp-project-id":
        return None
    dataset = os.getenv("DATASET", "cloud_bill_detective").strip() or "cloud_bill_detective"
    return project_id, dataset


def _get_data_dir() -> Path:
    return Path(os.getenv("DATA_DIR", str(ROOT_DIR / "data")))


def is_safe_select(sql: str) -> bool:
    """Allow only a single read-only SELECT or WITH query without write keywords."""
    if not isinstance(sql, str):
        return False

    cleaned = sql.strip()
    if not cleaned:
        return False

    # Allow at most one trailing semicolon; reject multi-statement queries.
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if not cleaned or ";" in cleaned:
        return False

    # Block SQL comments that could hide stacked or obfuscated statements.
    if "--" in cleaned or "/*" in cleaned or "*/" in cleaned:
        return False

    upper_head = cleaned.lstrip("(").upper()
    if not (upper_head.startswith("SELECT") or upper_head.startswith("WITH")):
        return False

    # Ensure SELECT/WITH is a full keyword token, not e.g. SELECTOR.
    if not re.match(r"^\(*\s*(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        return False

    if FORBIDDEN_SQL_RE.search(cleaned):
        return False

    return True


def validate_service(service: str) -> str:
    """Validate service filter name with a strict allowlist regex."""
    cleaned = service.strip()
    if not SERVICE_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid service name: {service!r}")
    return cleaned


def validate_date(target_date: str) -> str:
    """Validate YYYY-MM-DD date string with regex and calendar check."""
    cleaned = target_date.strip()
    if not DATE_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid date format (expected YYYY-MM-DD): {target_date!r}")
    date.fromisoformat(cleaned)
    return cleaned


def enforce_row_limit(sql: str, max_rows: int = MAX_ROWS) -> str:
    """Wrap a validated SELECT/WITH statement with a strict row cap."""
    if not is_safe_select(sql):
        raise ValueError("Unsafe SQL rejected before applying row limit.")
    stripped = sql.strip().rstrip(";").strip()
    bounded = max(1, min(int(max_rows), MAX_ROWS))
    return f"SELECT * FROM ({stripped}) AS _bounded_query LIMIT {bounded}"


def _run_bq_query(sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    """Execute a read-only BigQuery SQL query with row cap."""
    config = _get_bq_config()
    if config is None:
        raise RuntimeError("BigQuery is not configured (set PROJECT_ID or use offline mode).")

    bounded_sql = enforce_row_limit(sql, MAX_ROWS)
    from google.cloud import bigquery  # Imported lazily so offline tests do not require GCP SDK.

    project_id, _ = config
    client = bigquery.Client(project=project_id)
    job_config = bigquery.QueryJobConfig(query_parameters=params or [])
    rows = client.query(bounded_sql, job_config=job_config).result(max_results=MAX_ROWS)
    return [dict(row.items()) for row in rows][:MAX_ROWS]


def run_readonly_query(sql: str) -> dict[str, Any]:
    """Run a single read-only SELECT or WITH query against BigQuery (capped at 200 rows)."""
    if not is_safe_select(sql):
        return {
            "status": "blocked",
            "error": "Blocked unsafe SQL: only a single read-only SELECT or WITH query is allowed.",
            "rows": [],
        }

    config = _get_bq_config()
    if config is None:
        return {
            "status": "offline",
            "error": "Live BigQuery is not configured (PROJECT_ID is unset). Use offline tools or set PROJECT_ID.",
            "rows": [],
        }

    rows = _run_bq_query(sql)
    return {
        "status": "ok",
        "row_count": len(rows),
        "row_cap": MAX_ROWS,
        "rows": rows,
    }


def _explain_spike_offline(target_date: str, service: str, fx: float) -> dict[str, Any]:
    """Find and explain daily cost spikes from local billing.csv."""
    billing_path = _get_data_dir() / "billing.csv"
    daily_by_service: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    daily_by_resource: dict[tuple[str, str], dict[str, float]] = defaultdict(lambda: defaultdict(float))

    with billing_path.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            svc = row["service"].strip()
            if service and svc != service:
                continue
            dt = row["usage_date"].strip()
            rid = row["resource_id"].strip()
            cost = float(row["cost_usd"])
            daily_by_service[svc][dt] += cost
            daily_by_resource[(svc, dt)][rid] += cost

    spikes: list[dict[str, Any]] = []
    for svc, date_map in daily_by_service.items():
        sorted_dates = sorted(date_map.keys())
        for idx, dt in enumerate(sorted_dates):
            if target_date and dt != target_date:
                continue
            prior_dates = sorted_dates[max(0, idx - 7) : idx]
            if not prior_dates:
                continue
            baseline = sum(date_map[d] for d in prior_dates) / len(prior_dates)
            day_cost = date_map[dt]
            delta = round(day_cost - baseline, 2)
            if target_date or (baseline > 0 and day_cost >= baseline * 1.5 and delta >= 10.0):
                top_resources = sorted(
                    daily_by_resource[(svc, dt)].items(),
                    key=lambda item: -item[1],
                )[:5]
                spikes.append(
                    {
                        "service": svc,
                        "usage_date": dt,
                        "daily_cost_usd": round(day_cost, 2),
                        "daily_cost_inr": round(day_cost * fx, 2),
                        "prior_7d_avg_usd": round(baseline, 2),
                        "delta_usd": delta,
                        "delta_inr": round(delta * fx, 2),
                        "top_resources": [
                            {"resource_id": rid, "cost_usd": round(val, 2)}
                            for rid, val in top_resources
                        ],
                    }
                )

    spikes.sort(key=lambda item: (-item["delta_usd"], item["usage_date"]))
    return {
        "source": "offline_csv",
        "fx_inr_per_usd": fx,
        "spikes": spikes[:MAX_ROWS],
    }


def explain_spike(target_date: str = "", service: str = "") -> dict[str, Any]:
    """Explain why the GCP bill jumped on a specific date or at the largest detected spike."""
    validated_date = validate_date(target_date) if target_date.strip() else ""
    validated_service = validate_service(service) if service.strip() else ""
    fx = get_fx_rate()

    config = _get_bq_config()
    if config is None:
        return _explain_spike_offline(validated_date, validated_service, fx)

    project_id, dataset = config
    from google.cloud import bigquery

    params = []
    filters = ["1=1"]
    if validated_date:
        filters.append("a.usage_date = @target_date")
        params.append(bigquery.ScalarQueryParameter("target_date", "DATE", validated_date))
    if validated_service:
        filters.append("a.service = @service")
        params.append(bigquery.ScalarQueryParameter("service", "STRING", validated_service))

    where_clause = " AND ".join(filters)
    sql = f"""
    SELECT
      a.service,
      CAST(a.usage_date AS STRING) AS usage_date,
      a.daily_cost_usd,
      a.upper_bound_usd,
      a.anomaly_probability,
      b.resource_id,
      ROUND(SUM(b.cost_usd), 2) AS resource_cost_usd
    FROM `{project_id}.{dataset}.cost_anomalies` a
    JOIN `{project_id}.{dataset}.billing` b
      ON a.service = b.service AND a.usage_date = b.usage_date
    WHERE {where_clause}
    GROUP BY a.service, a.usage_date, a.daily_cost_usd, a.upper_bound_usd, a.anomaly_probability, b.resource_id
    ORDER BY a.usage_date DESC, resource_cost_usd DESC
    """
    rows = _run_bq_query(sql, params=params)
    for row in rows:
        row["daily_cost_inr"] = round(float(row["daily_cost_usd"]) * fx, 2)
        row["resource_cost_inr"] = round(float(row["resource_cost_usd"]) * fx, 2)

    return {
        "source": "bigquery_cost_anomalies",
        "fx_inr_per_usd": fx,
        "spikes": rows,
    }


def _get_forecast_offline(service: str, fx: float) -> dict[str, Any]:
    """Estimate next 30 days per service from trailing 14-day averages in billing.csv."""
    billing_path = _get_data_dir() / "billing.csv"
    daily_by_service: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    with billing_path.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            svc = row["service"].strip()
            if service and svc != service:
                continue
            daily_by_service[svc][row["usage_date"].strip()] += float(row["cost_usd"])

    forecasts = []
    for svc, date_map in sorted(daily_by_service.items()):
        recent_dates = sorted(date_map.keys())[-14:]
        avg_daily = sum(date_map[d] for d in recent_dates) / len(recent_dates)
        next_30d_usd = round(avg_daily * 30.0, 2)
        forecasts.append(
            {
                "service": svc,
                "next_30d_usd": next_30d_usd,
                "next_30d_inr": round(next_30d_usd * fx, 2),
                "avg_daily_usd": round(avg_daily, 2),
            }
        )

    forecasts.sort(key=lambda item: -item["next_30d_usd"])
    return {
        "source": "offline_trailing_projection",
        "fx_inr_per_usd": fx,
        "forecasts": forecasts,
    }


def get_forecast(service: str = "") -> dict[str, Any]:
    """Get the next 30 days cost forecast per service from BigQuery ARIMA_PLUS or offline CSV."""
    validated_service = validate_service(service) if service.strip() else ""
    fx = get_fx_rate()

    config = _get_bq_config()
    if config is None:
        return _get_forecast_offline(validated_service, fx)

    project_id, dataset = config
    from google.cloud import bigquery

    params = []
    where_clause = ""
    if validated_service:
        where_clause = "WHERE service = @service"
        params.append(bigquery.ScalarQueryParameter("service", "STRING", validated_service))

    sql = f"""
    SELECT
      service,
      ROUND(SUM(predicted_cost_usd), 2) AS next_30d_usd,
      ROUND(SUM(lower_bound_usd), 2) AS lower_bound_30d_usd,
      ROUND(SUM(upper_bound_usd), 2) AS upper_bound_30d_usd,
      CAST(MIN(forecast_date) AS STRING) AS start_date,
      CAST(MAX(forecast_date) AS STRING) AS end_date
    FROM `{project_id}.{dataset}.forecast_30d`
    {where_clause}
    GROUP BY service
    ORDER BY next_30d_usd DESC
    """
    rows = _run_bq_query(sql, params=params)
    for row in rows:
        row["next_30d_inr"] = round(float(row["next_30d_usd"]) * fx, 2)

    return {
        "source": "bigquery_arima_plus",
        "fx_inr_per_usd": fx,
        "forecasts": rows,
    }


def get_top_leaks(limit: int = 10) -> dict[str, Any]:
    """Return ranked cloud billing leaks with USD, INR, reason, and text-only fix commands."""
    bounded_limit = max(1, min(int(limit), MAX_ROWS))
    fx = get_fx_rate()

    config = _get_bq_config()
    if config is None:
        leaks = detect_leaks(data_dir=_get_data_dir(), fx_inr_per_usd=fx)[:bounded_limit]
        total_usd = round(sum(item["monthly_usd"] for item in leaks), 2)
        return {
            "source": "offline_csv",
            "fx_inr_per_usd": fx,
            "total_monthly_usd": total_usd,
            "total_monthly_inr": round(total_usd * fx, 2),
            "leaks": leaks,
            "footer": "Review before running.",
        }

    project_id, dataset = config
    sql = f"""
    SELECT
      resource_id,
      leak_type,
      monthly_usd,
      service,
      team,
      env,
      CAST(first_seen AS STRING) AS first_seen,
      CAST(last_seen AS STRING) AS last_seen,
      days_billed,
      reason
    FROM `{project_id}.{dataset}.leaks`
    ORDER BY monthly_usd DESC, resource_id ASC
    LIMIT {bounded_limit}
    """
    rows = _run_bq_query(sql)
    for row in rows:
        monthly_usd = float(row["monthly_usd"])
        row["monthly_inr"] = round(monthly_usd * fx, 2)
        row["fix_command"] = build_fix_command(row["leak_type"], row["resource_id"])

    total_usd = round(sum(float(item["monthly_usd"]) for item in rows), 2)
    return {
        "source": "bigquery_leaks",
        "fx_inr_per_usd": fx,
        "total_monthly_usd": total_usd,
        "total_monthly_inr": round(total_usd * fx, 2),
        "leaks": rows,
        "footer": "Review before running.",
    }
