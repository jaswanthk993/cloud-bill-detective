---
name: cloud-bill-detective
description: Read-only GCP FinOps detective that finds billing leaks, flags cost spikes, forecasts 30-day spend, and prints USD/INR fix reports.
---

# Cloud Bill Detective Skill

Use this skill to explain why a Google Cloud bill jumped, forecast the next 30 days per service, detect waste leaks, and produce a plain-English savings report in USD and INR.

## Safety Rules (Always Enforce)
- **Read-only only:** Never execute, apply, or auto-run any `gcloud`, `bq`, or destructive command on cloud resources.
- **Human-in-the-loop fixes:** Output fix commands as text only, and end every savings report with `Review before running.`
- **Budget safety:** Before running live BigQuery or ADK commands on GCP, confirm a billing budget alert is active on the project.
- **SQL guardrails:** Only run single-statement `SELECT` or `WITH` queries, capped at 200 rows.

---

## Path A: Offline Quick Start (Zero GCP Cost)

Run this from a clean clone to generate 90 days of synthetic billing data, score detection against the 5 planted leaks, and verify all tests:

```bash
pip install -r requirements.txt
python generate_billing_data.py --out-dir data --seed 42 --days 90
python detect_leaks.py --data-dir data --fx 85.0
python evals/score.py --data-dir data --fx 85.0
pytest -q tests
```

Expected result:
- `evals/score.py` prints `Recall: 100.0%` and `False alarms: 0`.
- `detect_leaks.py` prints all 5 leaks ranked by monthly USD and INR, ending with `Review before running.`.
- `pytest -q tests` passes all tests.

---

## Path B: Live GCP BigQuery & BQML Pipeline

### 1. Configure environment variables
Ask the user for their `PROJECT_ID` and confirm a **budget alert** exists before continuing.

```bash
export PROJECT_ID="your-gcp-project-id"
export DATASET="cloud_bill_detective"
export REGION="us-central1"
export FX_INR_PER_USD="85.0"
```

### 2. Generate data and create the BigQuery dataset
```bash
python generate_billing_data.py --out-dir data --seed 42 --days 90
bq --location="${REGION}" mk --dataset --exists "${PROJECT_ID}:${DATASET}" || bq --location="${REGION}" mk --dataset "${PROJECT_ID}:${DATASET}"
```

### 3. Run SQL 01 to create partitioned/clustered tables
```bash
sed -e "s/\${PROJECT_ID}/${PROJECT_ID}/g" -e "s/\${DATASET}/${DATASET}/g" sql/01_create_tables.sql | bq query --use_legacy_sql=false
```

### 4. Load CSVs into BigQuery
```bash
bq load --replace=true --source_format=CSV --skip_leading_rows=1 \
  "${PROJECT_ID}:${DATASET}.billing" data/billing.csv \
  usage_date:DATE,service:STRING,sku:STRING,resource_id:STRING,team:STRING,env:STRING,cost_usd:FLOAT64

bq load --replace=true --source_format=CSV --skip_leading_rows=1 \
  "${PROJECT_ID}:${DATASET}.resources" data/resources.csv \
  resource_id:STRING,service:STRING,team:STRING,env:STRING,avg_cpu_pct:FLOAT64,attached:STRING,min_instances:INT64,requests_per_day:INT64
```

### 5. Train BQML ARIMA_PLUS forecast, detect anomalies, and run waste rules
```bash
sed -e "s/\${PROJECT_ID}/${PROJECT_ID}/g" -e "s/\${DATASET}/${DATASET}/g" sql/02_forecast_model.sql | bq query --use_legacy_sql=false
sed -e "s/\${PROJECT_ID}/${PROJECT_ID}/g" -e "s/\${DATASET}/${DATASET}/g" sql/03_anomaly_detection.sql | bq query --use_legacy_sql=false
sed -e "s/\${PROJECT_ID}/${PROJECT_ID}/g" -e "s/\${DATASET}/${DATASET}/g" sql/04_waste_rules.sql | bq query --use_legacy_sql=false
```

### 6. Verify output tables
```bash
bq query --use_legacy_sql=false "SELECT service, COUNT(*) AS forecast_days, ROUND(SUM(predicted_cost_usd), 2) AS next_30d_usd FROM \`${PROJECT_ID}.${DATASET}.forecast_30d\` GROUP BY service ORDER BY next_30d_usd DESC"
bq query --use_legacy_sql=false "SELECT service, usage_date, daily_cost_usd, anomaly_probability FROM \`${PROJECT_ID}.${DATASET}.cost_anomalies\` ORDER BY usage_date DESC LIMIT 20"
bq query --use_legacy_sql=false "SELECT resource_id, leak_type, monthly_usd, reason FROM \`${PROJECT_ID}.${DATASET}.leaks\` ORDER BY monthly_usd DESC"
```

---

## Path C: ADK Multi-Agent Chat Demo

1. Ensure `.env` (or environment variables) has `PROJECT_ID`, `DATASET`, `FX_INR_PER_USD`, and either `GOOGLE_API_KEY` (with `GOOGLE_GENAI_USE_VERTEXAI=FALSE`) or Vertex AI credentials.
2. Start the ADK web UI:
   ```bash
   adk web agents
   ```
3. Select `bill_detective` and run these three prompts:
   - `"Why did my bill jump?"` -> routes to `spend_analyst` (`explain_spike`)
   - `"Which leak costs the most?"` -> routes to `waste_finder` (`get_top_leaks`)
   - `"Write this week's savings report."` -> routes to `action_writer` (`get_top_leaks`)

Every response must cite exact dates/resources/amounts from tool outputs, state the INR rate, and end action reports with `Review before running.`.
