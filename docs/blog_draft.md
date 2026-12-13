# How I Built Cloud Bill Detective: Planted-Leak Scoring and Read-Only FinOps Agents on GCP

Small teams on Google Cloud often wake up to an unexpected bill spike without knowing whether it came from an idle VM, an orphaned disk, a warm Cloud Run service, an ownerless test cluster, or an unpartitioned BigQuery scan.

For **Google Code Vipassana Season 17 (Skill-Ville)**, I built **Cloud Bill Detective**: a read-only Agent Skill and Google ADK multi-agent assistant that answers *"Why did my bill jump?"* with concrete dates, USD and INR costs, and copy-paste fix commands in seconds.

Two design choices shape the entire project:
1. **Planted-leak scoring before trusting any detector.**
2. **Strict read-only safety everywhere — no agent can ever touch a live cloud resource.**

---

## 1. Why Start With Planted-Leak Scoring?

Most cost-analysis demos run SQL on sample data and eyeball the output. That breaks down the moment rules drift or start flagging healthy production workloads.

Instead, `generate_billing_data.py` generates a deterministic 90-day GCP billing dataset (`billing.csv` + `resources.csv`) alongside an answer key (`leaks.json`) with **5 planted leaks** and **8 healthy/boundary resources**:

- **5 planted leaks:**
  1. `idle_vm` (`vm-legacy-worker-01`) — Compute Engine, attached, 2.1% avg CPU across 90 days.
  2. `unattached_disk` (`disk-orphan-staging-04`) — `attached = 'false'`.
  3. `cloud_run_min_instances` (`cr-pdf-renderer`) — `min_instances = 3`, only 12 requests/day.
  4. `forgotten_test_cluster` (`gke-loadtest-nov`) — `env = 'test'`, empty owner `team`, billed 45 days.
  5. `bigquery_full_scan` (`bq-unpartitioned-events-scan`) — BigQuery spend line appearing after `history_start` on day 70, creating a sharp spike.

- **Boundary cases to catch false alarms:**
  - A canary VM with 3.5% CPU billed for only 10 days (`< 30` days -> must NOT fire `idle_vm`).
  - A busy Cloud Run service with `min_instances = 2` and 18,400 requests/day (`>= 100` -> must NOT fire).
  - A QA cluster in `env = 'test'` with `team = 'qa-infra'` (has an owner -> must NOT fire).
  - A baseline BigQuery job present since day 0 (`first_seen == history_start` -> must NOT fire).

Running `python evals/score.py` checks our detector against `leaks.json` and enforces **100% recall with zero false alarms** on every change.

---

## 2. Keeping SQL and Python Rules From Drifting

In the architecture, BigQuery (`sql/04_waste_rules.sql`) runs the warehouse rules while `detect_leaks.py` runs the exact same rules offline. To prevent the two implementations from diverging:

- All numeric thresholds live as `DECLARE` constants at the top of `sql/04_waste_rules.sql`.
- `tests/test_rules_sync.py` parses those `DECLARE` statements from the SQL file and asserts they match `detect_leaks.py` on every `pytest` run.

---

## 3. Read-Only Safety by Construction

Giving an LLM agent access to cloud billing or CLI tools demands hard guardrails:

1. **No mutation tools exist.** None of the ADK agents (`bill_detective`, `spend_analyst`, `forecaster`, `waste_finder`, `action_writer`) have tools that run `gcloud` or modify BigQuery tables. Fix commands are generated as plain text and every report ends with `Review before running.`.
2. **`is_safe_select` query gate.** Any ad-hoc query passed to `run_readonly_query` must be a single statement starting with `SELECT` or `WITH`, cannot contain `;` mid-query or SQL comments (`--`, `/*`), and blocks write/DDL/DCL keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `MERGE`, `CREATE`, `ALTER`, `TRUNCATE`, `GRANT`, `EXECUTE`, etc.).
3. **Regex input validation and 200-row cap.** Service names and `YYYY-MM-DD` dates are validated with strict regexes before touching SQL, and every query is wrapped with `LIMIT 200`.

---

## 4. BigQuery ML + Google ADK Multi-Agent Flow

Once data lands in BigQuery (`billing` partitioned by `usage_date` and clustered by `service, resource_id`):
- `sql/02_forecast_model.sql` trains a BQML `ARIMA_PLUS` model per service and materializes `forecast_30d`.
- `sql/03_anomaly_detection.sql` calls `ML.DETECT_ANOMALIES` to populate `cost_anomalies`.
- `sql/04_waste_rules.sql` populates `leaks`.

On top of those tables, the `bill_detective` root agent (`gemini-2.5-flash`) routes user questions to four focused sub-agents (`spend_analyst`, `forecaster`, `waste_finder`, `action_writer`), converting every USD cost to INR using `FX_INR_PER_USD` so founders and engineers immediately see the local budget impact.

---

## Try It Yourself

Clone the repo and run the 60-second offline quick start, or follow `skills/cloud-bill-detective/SKILL.md` in Cloud Shell to run the full BigQuery + ADK stack.
