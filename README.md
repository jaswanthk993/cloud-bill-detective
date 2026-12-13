# Cloud Bill Detective

Ask **"Why did my bill jump?"** and get the root cause, monthly cost in **USD and INR**, and a copy-paste **fix command** in seconds. Built for **Google Code Vipassana Season 17 (Skill-Ville)** as a strictly **read-only** Agent Skill and Google ADK multi-agent app.

> **Read-Only Guarantee:** No script, SQL query, or AI agent ever modifies or deletes cloud resources. Fix commands are printed as plain text for a human to review first.

---

## Quick Start (Offline — 60 Seconds, Zero Cloud Cost)

```bash
pip install -r requirements.txt
python generate_billing_data.py --out-dir data --seed 42 --days 90
python detect_leaks.py --data-dir data --fx 85.0
python evals/score.py --data-dir data --fx 85.0
pytest -q tests
```

What you will see:
- `data/billing.csv`, `data/resources.csv`, and `data/leaks.json` (90 days, 5 planted leaks, 8 healthy baseline resources).
- A ranked savings report in USD and INR ending with `Review before running.`.
- `evals/score.py` confirming **Recall: 100.0%** and **False alarms: 0**.

---

## Architecture

```text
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
        ADK agents (bill_detective) -> read-only tools -> weekly report
```

### Multi-Agent Design (`agents/bill_detective/`)
- **`bill_detective`** (`gemini-2.5-flash`): Root orchestrator that routes each question.
- **`spend_analyst`**: Explains daily cost jumps (`explain_spike`, `run_readonly_query`).
- **`forecaster`**: Summarizes 30-day per-service spend forecasts (`get_forecast`).
- **`waste_finder`**: Ranks active leaks (`get_top_leaks`).
- **`action_writer`**: Writes the weekly USD + INR savings report (`get_top_leaks`).

### The 5 Waste Rules (`sql/04_waste_rules.sql` & `detect_leaks.py`)
1. `idle_vm` — Compute Engine, attached, avg CPU `< 5%`, billed `30+` days.
2. `unattached_disk` — `attached = 'false'`.
3. `cloud_run_min_instances` — Cloud Run, `min_instances > 0`, `< 100` requests/day.
4. `forgotten_test_cluster` — `env = 'test'`, empty `team`, billed `14+` days.
5. `bigquery_full_scan` — BigQuery cost line first seen after `history_start`.

Thresholds live at the top of [`sql/04_waste_rules.sql`](sql/04_waste_rules.sql) and are verified in sync with [`detect_leaks.py`](detect_leaks.py) by [`tests/test_rules_sync.py`](tests/test_rules_sync.py).

---

## Running on Live GCP + ADK

Follow [`skills/cloud-bill-detective/SKILL.md`](skills/cloud-bill-detective/SKILL.md) step by step:
1. Set `PROJECT_ID`, `DATASET`, `REGION`, `FX_INR_PER_USD` and confirm a budget alert exists.
2. Create the dataset, run `sql/01_create_tables.sql`, and load `data/billing.csv` + `data/resources.csv`.
3. Run `sql/02_forecast_model.sql`, `sql/03_anomaly_detection.sql`, and `sql/04_waste_rules.sql`.
4. Start `adk web agents` and ask:
   - `"Why did my bill jump?"`
   - `"Which leak costs the most?"`
   - `"Write this week's savings report."`

---

## Status

| Component | Status | Notes |
|---|---|---|
| Synthetic generator (`generate_billing_data.py`) | **Tested locally** | Deterministic 90-day dataset + 5 planted leaks (`tests/test_generator.py`) |
| Offline detector & scorer (`detect_leaks.py`, `evals/score.py`) | **Tested locally** | 100% recall, 0 false alarms (`tests/test_detector_and_eval.py`) |
| SQL/Python rule sync & read-only SQL guards (`is_safe_select`) | **Tested locally** | Threshold sync, write-blocking, regex & 200-row cap verified (`tests/test_rules_sync.py`, `tests/test_safety_and_tools.py`) |
| BigQuery SQL (`sql/01`–`sql/04`) | **Not yet run live** | Pending `PROJECT_ID` + budget alert confirmation on GCP |
| ADK web chat demo (`adk web agents`) | **Not yet run live** | Tool logic tested in offline mode; live `adk web agents` run pending `google-adk` + API key / GCP project |
| Extensions (`sql/extensions/`, `infra/mcp_toolbox.yaml`) | **Reference drafts** | Planned AlloyDB, Iceberg, Knowledge Catalog, and MCP Toolbox configs |

---

## Project Layout

- [`skills/cloud-bill-detective/SKILL.md`](skills/cloud-bill-detective/SKILL.md) — End-to-end Agent Skill instructions
- [`generate_billing_data.py`](generate_billing_data.py) — Seeded 90-day billing & resource generator
- [`detect_leaks.py`](detect_leaks.py) — Offline leak detector and USD/INR report formatter
- [`evals/score.py`](evals/score.py) — Recall and false-alarm scorer against `leaks.json`
- [`sql/`](sql/) — BigQuery schema, `ARIMA_PLUS` forecast, anomaly detection, and waste rules
- [`agents/bill_detective/`](agents/bill_detective/) — Google ADK multi-agent app and read-only tools
- [`tests/`](tests/) — `pytest` suite
- [`docs/`](docs/) — PRD, DRD, and technical blog draft
