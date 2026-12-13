# DRD: Cloud Bill Detective (Design Requirements)

## 1. Architecture
```
billing.csv + resources.csv
        |
   BigQuery tables (billing partitioned by usage_date, clustered by service, resource_id)
        |
  +-----+-----------------------+
  |                             |
BQML ARIMA_PLUS          SQL waste rules (sql/04)
(forecast, anomalies)           |
  |                             v
  +--------> leaks / cost_anomalies / forecast_30d
                      |
        AlloyDB open_leaks (live status)   <- planned federation
                      |
        ADK agents -> read-only tools -> weekly report
```

## 2. Data model
**billing**: usage_date DATE, service, sku, resource_id, team, env, cost_usd FLOAT64
**resources**: resource_id, service, team, env, avg_cpu_pct, attached ('true'/'false'), min_instances, requests_per_day
**leaks** (output): resource_id, leak_type, monthly_usd
**AlloyDB open_leaks**: resource_id PK, leak_type, monthly_usd, status (open | acknowledged | fixed), owner_team, first_flagged, note

## 3. Detection rules (single source of truth: `sql/04_waste_rules.sql`, mirrored in `detect_leaks.py`)
| Leak | Rule |
|---|---|
| idle_vm | Compute Engine, attached, avg CPU < 5%, billed 30+ days |
| unattached_disk | attached = 'false' |
| cloud_run_min_instances | Cloud Run, min_instances > 0, requests/day < 100 |
| forgotten_test_cluster | env = 'test', empty team, billed 14+ days |
| bigquery_full_scan | BigQuery cost line first seen after history start |
Thresholds live at the top of the SQL file.

## 4. Agent design (Google ADK, model `gemini-2.5-flash`)
| Agent | Job | Tools |
|---|---|---|
| bill_detective (root) | Routes the question | sub-agents |
| spend_analyst | Why a bill jumped on a date | explain_spike, run_readonly_query |
| forecaster | Next 30 days per service | get_forecast |
| waste_finder | Ranked leaks | get_top_leaks |
| action_writer | Weekly report with fix text | get_top_leaks |

Shared rules: read-only, show evidence, never guess costs, state the INR rate.

## 5. Safety design
- `is_safe_select`: one statement only, must start with SELECT/WITH, blocks write keywords.
- Tool inputs (service, date) are validated by regex before use in SQL.
- No tool executes fix commands. The report ends with "Review before running."
- Row cap of 200 per query.

## 6. Interfaces
- CLI: `generate_billing_data.py`, `detect_leaks.py --fx`, `evals/score.py`.
- `adk web agents` for the chat demo.
- Env vars: PROJECT_ID, DATASET, REGION, FX_INR_PER_USD.

## 7. Report format
For each leak: resource, type, monthly USD and INR, why (with dates and amounts), fix command. Header states the INR rate. Footer: "Review before running."

## 8. Design principles
Read-only first. Plain English. One rule set, two implementations (SQL and Python) kept in sync by tests. Honest status in the README.

## 9. Planned extensions
Iceberg history tables via the Lakehouse lab; AlloyDB federated queries from BigQuery; MCP Toolbox for BigQuery access; real Cloud Billing export mapping.

## 10. Definition of done
All tests pass; SQL and agents run on a live project; README status updated; blog published; submission sent.
