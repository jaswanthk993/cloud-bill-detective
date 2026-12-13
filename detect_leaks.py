"""Offline read-only GCP waste detector mirroring sql/04_waste_rules.sql."""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path

# Thresholds kept in sync with sql/04_waste_rules.sql (verified by tests).
IDLE_VM_MAX_CPU_PCT = 5.0
IDLE_VM_MIN_DAYS = 30
CLOUD_RUN_MAX_REQUESTS_PER_DAY = 100.0
FORGOTTEN_TEST_MIN_DAYS = 14
DEFAULT_FX_INR_PER_USD = 85.0


def build_fix_command(leak_type: str, resource_id: str) -> str:
    """Return a human-reviewable fix command string (never executed)."""
    commands = {
        "idle_vm": f"gcloud compute instances stop {resource_id} --zone=us-central1-a",
        "unattached_disk": (
            f"gcloud compute disks snapshot {resource_id} --zone=us-central1-a && "
            f"gcloud compute disks delete {resource_id} --zone=us-central1-a"
        ),
        "cloud_run_min_instances": (
            f"gcloud run services update {resource_id} --min-instances=0 --region=us-central1"
        ),
        "forgotten_test_cluster": (
            f"gcloud container clusters delete {resource_id} --region=us-central1"
        ),
        "bigquery_full_scan": (
            f"bq update --require_partition_filter=true analytics.{resource_id} "
            f"# Also replace SELECT * with explicit columns and a partition WHERE filter"
        ),
    }
    return commands.get(leak_type, f"# Inspect {resource_id} manually in Cloud Console")


def _load_billing_summary(billing_path: Path) -> tuple[str, dict[str, dict]]:
    """Aggregate daily billing rows by resource_id."""
    history_start: str | None = None
    summary: dict[str, dict] = {}

    with billing_path.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            usage_date = row["usage_date"].strip()
            resource_id = row["resource_id"].strip()
            cost_usd = float(row["cost_usd"])

            if history_start is None or usage_date < history_start:
                history_start = usage_date

            entry = summary.setdefault(
                resource_id,
                {
                    "service": row["service"].strip(),
                    "dates": set(),
                    "total_cost": 0.0,
                    "first_seen": usage_date,
                    "last_seen": usage_date,
                },
            )
            entry["dates"].add(usage_date)
            entry["total_cost"] += cost_usd
            if usage_date < entry["first_seen"]:
                entry["first_seen"] = usage_date
            if usage_date > entry["last_seen"]:
                entry["last_seen"] = usage_date

    if history_start is None:
        raise ValueError(f"No billing rows found in {billing_path}")

    return history_start, summary


def detect_leaks(data_dir: Path, fx_inr_per_usd: float = DEFAULT_FX_INR_PER_USD) -> list[dict]:
    """Detect cloud billing leaks using the exact 5 rules from sql/04_waste_rules.sql."""
    billing_path = data_dir / "billing.csv"
    resources_path = data_dir / "resources.csv"
    history_start, billing_summary = _load_billing_summary(billing_path)

    leaks: list[dict] = []
    with resources_path.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            resource_id = row["resource_id"].strip()
            b = billing_summary.get(resource_id)
            if not b:
                continue

            service = row["service"].strip()
            team = row["team"].strip()
            env = row["env"].strip().lower()
            avg_cpu_pct = float(row["avg_cpu_pct"])
            attached = row["attached"].strip().lower()
            min_instances = int(float(row["min_instances"]))
            requests_per_day = int(float(row["requests_per_day"]))

            days_billed = len(b["dates"])
            total_cost = round(b["total_cost"], 2)
            monthly_usd = round((b["total_cost"] / days_billed) * 30.0, 2)
            monthly_inr = round(monthly_usd * fx_inr_per_usd, 2)
            first_seen = b["first_seen"]
            last_seen = b["last_seen"]

            matched: tuple[str, str] | None = None

            if (
                service == "Compute Engine"
                and attached == "true"
                and avg_cpu_pct < IDLE_VM_MAX_CPU_PCT
                and days_billed >= IDLE_VM_MIN_DAYS
            ):
                matched = (
                    "idle_vm",
                    f"Compute Engine VM is attached with {avg_cpu_pct:.1f}% avg CPU "
                    f"(< {IDLE_VM_MAX_CPU_PCT:.1f}%) across {days_billed} days "
                    f"({first_seen} to {last_seen}, ${total_cost:.2f} total).",
                )
            elif attached == "false":
                matched = (
                    "unattached_disk",
                    f"Resource is unattached (attached='false') across {days_billed} days "
                    f"({first_seen} to {last_seen}, ${total_cost:.2f} total).",
                )
            elif (
                service == "Cloud Run"
                and min_instances > 0
                and requests_per_day < CLOUD_RUN_MAX_REQUESTS_PER_DAY
            ):
                matched = (
                    "cloud_run_min_instances",
                    f"Cloud Run keeps min_instances={min_instances} warm with only "
                    f"{requests_per_day} requests/day (< {int(CLOUD_RUN_MAX_REQUESTS_PER_DAY)}) "
                    f"from {first_seen} to {last_seen} (${total_cost:.2f} total).",
                )
            elif env == "test" and team == "" and days_billed >= FORGOTTEN_TEST_MIN_DAYS:
                matched = (
                    "forgotten_test_cluster",
                    f"Test resource has no owner team and stayed billed for {days_billed} days "
                    f"({first_seen} to {last_seen}, ${total_cost:.2f} total).",
                )
            elif service == "BigQuery" and first_seen > history_start:
                matched = (
                    "bigquery_full_scan",
                    f"New BigQuery spend line first appeared on {first_seen} "
                    f"(after history start {history_start}), costing ${total_cost:.2f} "
                    f"over {days_billed} days through {last_seen}.",
                )

            if matched is None:
                continue

            leak_type, reason = matched
            leaks.append(
                {
                    "resource_id": resource_id,
                    "leak_type": leak_type,
                    "service": service,
                    "team": team,
                    "env": env,
                    "monthly_usd": monthly_usd,
                    "monthly_inr": monthly_inr,
                    "first_seen": first_seen,
                    "last_seen": last_seen,
                    "days_billed": days_billed,
                    "reason": reason,
                    "fix_command": build_fix_command(leak_type, resource_id),
                }
            )

    leaks.sort(key=lambda item: (-item["monthly_usd"], item["resource_id"]))
    return leaks


def format_report(leaks: list[dict], fx_inr_per_usd: float) -> str:
    """Format ranked leaks into the standard USD + INR savings report."""
    total_usd = round(sum(item["monthly_usd"] for item in leaks), 2)
    total_inr = round(total_usd * fx_inr_per_usd, 2)

    lines = [
        "Cloud Bill Detective - Weekly Savings Report (Read-Only)",
        f"FX Rate: 1 USD = {fx_inr_per_usd:.2f} INR",
        f"Leaks found: {len(leaks)} | Estimated monthly savings: ${total_usd:,.2f} (INR {total_inr:,.2f})",
        "",
    ]

    for idx, item in enumerate(leaks, start=1):
        lines.extend(
            [
                f"{idx}. {item['resource_id']} [{item['leak_type']}] ({item['service']})",
                f"   Monthly cost: ${item['monthly_usd']:,.2f} / INR {item['monthly_inr']:,.2f}",
                f"   Why: {item['reason']}",
                f"   Fix command: {item['fix_command']}",
                "",
            ]
        )

    lines.append("Review before running.")
    return "\n".join(lines)


def main() -> None:
    default_fx = float(os.getenv("FX_INR_PER_USD", str(DEFAULT_FX_INR_PER_USD)))
    parser = argparse.ArgumentParser(description="Detect GCP billing leaks from CSV data (read-only).")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="Directory with billing.csv and resources.csv")
    parser.add_argument("--fx", type=float, default=default_fx, help="INR per USD exchange rate")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text report")
    args = parser.parse_args()

    leaks = detect_leaks(data_dir=args.data_dir, fx_inr_per_usd=args.fx)
    if args.json:
        print(json.dumps({"fx_inr_per_usd": args.fx, "leaks": leaks}, indent=2))
    else:
        print(format_report(leaks, fx_inr_per_usd=args.fx))


if __name__ == "__main__":
    main()
