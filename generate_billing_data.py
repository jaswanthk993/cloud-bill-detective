"""Deterministic synthetic GCP billing and resource data generator."""

from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path


DEFAULT_END_DATE = date(2026, 12, 10)


@dataclass(frozen=True)
class ResourceSpec:
    """Specification for a synthetic GCP resource and its billing profile."""

    resource_id: str
    service: str
    sku: str
    team: str
    env: str
    avg_cpu_pct: float
    attached: str
    min_instances: int
    requests_per_day: int
    start_day: int
    end_day: int
    base_daily_usd: float
    planted_leak_type: str | None = None


RESOURCE_SPECS: tuple[ResourceSpec, ...] = (
    # --- 5 planted leaks ---
    ResourceSpec(
        resource_id="vm-legacy-worker-01",
        service="Compute Engine",
        sku="N2 Instance Core",
        team="backend",
        env="prod",
        avg_cpu_pct=2.1,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=0,
        end_day=89,
        base_daily_usd=14.00,
        planted_leak_type="idle_vm",
    ),
    ResourceSpec(
        resource_id="disk-orphan-staging-04",
        service="Compute Engine",
        sku="SSD backed PD Capacity",
        team="data",
        env="prod",
        avg_cpu_pct=0.0,
        attached="false",
        min_instances=0,
        requests_per_day=0,
        start_day=0,
        end_day=89,
        base_daily_usd=3.20,
        planted_leak_type="unattached_disk",
    ),
    ResourceSpec(
        resource_id="cr-pdf-renderer",
        service="Cloud Run",
        sku="CPU Allocation Time",
        team="payments",
        env="staging",
        avg_cpu_pct=1.5,
        attached="true",
        min_instances=3,
        requests_per_day=12,
        start_day=0,
        end_day=89,
        base_daily_usd=6.00,
        planted_leak_type="cloud_run_min_instances",
    ),
    ResourceSpec(
        resource_id="gke-loadtest-nov",
        service="Kubernetes Engine",
        sku="Autopilot Pod vCPU",
        team="",
        env="test",
        avg_cpu_pct=14.5,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=45,
        end_day=89,
        base_daily_usd=21.50,
        planted_leak_type="forgotten_test_cluster",
    ),
    ResourceSpec(
        resource_id="bq-unpartitioned-events-scan",
        service="BigQuery",
        sku="Analysis",
        team="analytics",
        env="prod",
        avg_cpu_pct=0.0,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=70,
        end_day=89,
        base_daily_usd=48.00,
        planted_leak_type="bigquery_full_scan",
    ),
    # --- Healthy baseline & boundary resources (must NOT trigger false alarms) ---
    ResourceSpec(
        resource_id="vm-api-prod-01",
        service="Compute Engine",
        sku="N2 Instance Core",
        team="core-api",
        env="prod",
        avg_cpu_pct=44.2,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=0,
        end_day=89,
        base_daily_usd=28.00,
    ),
    ResourceSpec(
        resource_id="vm-recent-canary-02",
        service="Compute Engine",
        sku="E2 Instance Core",
        team="core-api",
        env="staging",
        avg_cpu_pct=3.5,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=80,
        end_day=89,
        base_daily_usd=4.50,
    ),
    ResourceSpec(
        resource_id="cr-checkout-api",
        service="Cloud Run",
        sku="Request Count",
        team="checkout",
        env="prod",
        avg_cpu_pct=38.0,
        attached="true",
        min_instances=2,
        requests_per_day=18400,
        start_day=0,
        end_day=89,
        base_daily_usd=11.50,
    ),
    ResourceSpec(
        resource_id="gke-qa-owned",
        service="Kubernetes Engine",
        sku="Standard Cluster",
        team="qa-infra",
        env="test",
        avg_cpu_pct=22.0,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=0,
        end_day=89,
        base_daily_usd=16.00,
    ),
    ResourceSpec(
        resource_id="vm-ephemeral-bench",
        service="Compute Engine",
        sku="E2 Instance Core",
        team="",
        env="test",
        avg_cpu_pct=35.0,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=85,
        end_day=89,
        base_daily_usd=5.00,
    ),
    ResourceSpec(
        resource_id="bq-daily-rollup",
        service="BigQuery",
        sku="Analysis",
        team="analytics",
        env="prod",
        avg_cpu_pct=0.0,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=0,
        end_day=89,
        base_daily_usd=6.50,
    ),
    ResourceSpec(
        resource_id="sql-orders-primary",
        service="Cloud SQL",
        sku="Postgres vCPU",
        team="core-api",
        env="prod",
        avg_cpu_pct=51.0,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=0,
        end_day=89,
        base_daily_usd=19.00,
    ),
    ResourceSpec(
        resource_id="gcs-media-bucket",
        service="Cloud Storage",
        sku="Standard Storage",
        team="platform",
        env="prod",
        avg_cpu_pct=0.0,
        attached="true",
        min_instances=0,
        requests_per_day=0,
        start_day=0,
        end_day=89,
        base_daily_usd=4.20,
    ),
)


def generate_dataset(
    out_dir: Path,
    seed: int = 42,
    days: int = 90,
    end_date: date = DEFAULT_END_DATE,
) -> dict:
    """Generate billing.csv, resources.csv, and leaks.json deterministically."""
    if days < 35:
        raise ValueError("days must be at least 35 to support 30-day billing windows.")

    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    history_start = end_date - timedelta(days=days - 1)

    billing_rows: list[dict] = []
    resource_totals: dict[str, float] = {spec.resource_id: 0.0 for spec in RESOURCE_SPECS}
    resource_days: dict[str, int] = {spec.resource_id: 0 for spec in RESOURCE_SPECS}
    resource_dates: dict[str, list[str]] = {spec.resource_id: [] for spec in RESOURCE_SPECS}

    for day_idx in range(days):
        usage_dt = history_start + timedelta(days=day_idx)
        usage_str = usage_dt.isoformat()
        for spec in RESOURCE_SPECS:
            # Scale relative start/end days if user passes days != 90
            offset = days - 90
            active_start = max(0, spec.start_day + offset) if spec.start_day > 0 else 0
            active_end = min(days - 1, spec.end_day + offset)
            if not (active_start <= day_idx <= active_end):
                continue

            jitter = 1.0 + rng.uniform(-0.04, 0.04)
            cost_usd = round(spec.base_daily_usd * jitter, 2)
            billing_rows.append(
                {
                    "usage_date": usage_str,
                    "service": spec.service,
                    "sku": spec.sku,
                    "resource_id": spec.resource_id,
                    "team": spec.team,
                    "env": spec.env,
                    "cost_usd": f"{cost_usd:.2f}",
                }
            )
            resource_totals[spec.resource_id] += cost_usd
            resource_days[spec.resource_id] += 1
            resource_dates[spec.resource_id].append(usage_str)

    billing_path = out_dir / "billing.csv"
    with billing_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["usage_date", "service", "sku", "resource_id", "team", "env", "cost_usd"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(billing_rows)

    resources_path = out_dir / "resources.csv"
    with resources_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "resource_id",
                "service",
                "team",
                "env",
                "avg_cpu_pct",
                "attached",
                "min_instances",
                "requests_per_day",
            ],
            lineterminator="\n",
        )
        writer.writeheader()
        for spec in RESOURCE_SPECS:
            writer.writerow(
                {
                    "resource_id": spec.resource_id,
                    "service": spec.service,
                    "team": spec.team,
                    "env": spec.env,
                    "avg_cpu_pct": f"{spec.avg_cpu_pct:.1f}",
                    "attached": spec.attached,
                    "min_instances": spec.min_instances,
                    "requests_per_day": spec.requests_per_day,
                }
            )

    planted_leaks = []
    for spec in RESOURCE_SPECS:
        if spec.planted_leak_type is None:
            continue
        days_billed = resource_days[spec.resource_id]
        monthly_usd = round((resource_totals[spec.resource_id] / days_billed) * 30.0, 2)
        dates = resource_dates[spec.resource_id]
        planted_leaks.append(
            {
                "resource_id": spec.resource_id,
                "leak_type": spec.planted_leak_type,
                "service": spec.service,
                "team": spec.team,
                "env": spec.env,
                "monthly_usd": monthly_usd,
                "first_seen": dates[0],
                "last_seen": dates[-1],
                "days_billed": days_billed,
            }
        )

    planted_leaks.sort(key=lambda item: (-item["monthly_usd"], item["resource_id"]))

    answer_key = {
        "seed": seed,
        "days": days,
        "history_start": history_start.isoformat(),
        "history_end": end_date.isoformat(),
        "planted_leaks": planted_leaks,
    }
    leaks_path = out_dir / "leaks.json"
    leaks_path.write_text(json.dumps(answer_key, indent=2) + "\n", encoding="utf-8")

    return answer_key


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic GCP billing data and planted leaks.")
    parser.add_argument("--out-dir", type=Path, default=Path("data"), help="Output directory (default: data)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    parser.add_argument("--days", type=int, default=90, help="Number of billing days (default: 90)")
    args = parser.parse_args()

    result = generate_dataset(out_dir=args.out_dir, seed=args.seed, days=args.days)
    print(
        f"Generated {args.days} days ({result['history_start']} to {result['history_end']}) "
        f"with {len(result['planted_leaks'])} planted leaks in {args.out_dir}"
    )


if __name__ == "__main__":
    main()
