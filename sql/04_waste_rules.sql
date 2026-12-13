-- Step 4: Single source of truth for waste detection rules and thresholds.
-- Mirrored in detect_leaks.py and verified by tests/test_rules_sync.py.

DECLARE idle_vm_max_cpu_pct FLOAT64 DEFAULT 5.0;
DECLARE idle_vm_min_days INT64 DEFAULT 30;
DECLARE cloud_run_max_requests_per_day FLOAT64 DEFAULT 100.0;
DECLARE forgotten_test_min_days INT64 DEFAULT 14;

CREATE OR REPLACE TABLE `${PROJECT_ID}.${DATASET}.leaks` AS
WITH history_bounds AS (
  SELECT MIN(usage_date) AS history_start
  FROM `${PROJECT_ID}.${DATASET}.billing`
),
billing_agg AS (
  SELECT
    resource_id,
    ANY_VALUE(service) AS service,
    COUNT(DISTINCT usage_date) AS days_billed,
    MIN(usage_date) AS first_seen,
    MAX(usage_date) AS last_seen,
    ROUND(SUM(cost_usd), 2) AS total_cost_usd,
    ROUND(SUM(cost_usd) / COUNT(DISTINCT usage_date) * 30.0, 2) AS monthly_usd
  FROM `${PROJECT_ID}.${DATASET}.billing`
  GROUP BY resource_id
),
evaluated AS (
  SELECT
    r.resource_id,
    CASE
      WHEN r.service = 'Compute Engine'
        AND LOWER(r.attached) = 'true'
        AND r.avg_cpu_pct < idle_vm_max_cpu_pct
        AND b.days_billed >= idle_vm_min_days
        THEN 'idle_vm'
      WHEN LOWER(r.attached) = 'false'
        THEN 'unattached_disk'
      WHEN r.service = 'Cloud Run'
        AND r.min_instances > 0
        AND r.requests_per_day < cloud_run_max_requests_per_day
        THEN 'cloud_run_min_instances'
      WHEN LOWER(r.env) = 'test'
        AND TRIM(COALESCE(r.team, '')) = ''
        AND b.days_billed >= forgotten_test_min_days
        THEN 'forgotten_test_cluster'
      WHEN r.service = 'BigQuery'
        AND b.first_seen > h.history_start
        THEN 'bigquery_full_scan'
      ELSE NULL
    END AS leak_type,
    b.monthly_usd,
    r.service,
    r.team,
    r.env,
    b.first_seen,
    b.last_seen,
    b.days_billed,
    b.total_cost_usd,
    CASE
      WHEN r.service = 'Compute Engine'
        AND LOWER(r.attached) = 'true'
        AND r.avg_cpu_pct < idle_vm_max_cpu_pct
        AND b.days_billed >= idle_vm_min_days
        THEN FORMAT(
          'Compute Engine VM is attached with %.1f%% avg CPU (< %.1f%%) across %d days (%s to %s, $%.2f total).',
          r.avg_cpu_pct, idle_vm_max_cpu_pct, b.days_billed,
          CAST(b.first_seen AS STRING), CAST(b.last_seen AS STRING), b.total_cost_usd
        )
      WHEN LOWER(r.attached) = 'false'
        THEN FORMAT(
          'Resource is unattached (attached=false) across %d days (%s to %s, $%.2f total).',
          b.days_billed, CAST(b.first_seen AS STRING), CAST(b.last_seen AS STRING), b.total_cost_usd
        )
      WHEN r.service = 'Cloud Run'
        AND r.min_instances > 0
        AND r.requests_per_day < cloud_run_max_requests_per_day
        THEN FORMAT(
          'Cloud Run keeps min_instances=%d warm with only %d requests/day (< %d) from %s to %s ($%.2f total).',
          r.min_instances, r.requests_per_day, CAST(cloud_run_max_requests_per_day AS INT64),
          CAST(b.first_seen AS STRING), CAST(b.last_seen AS STRING), b.total_cost_usd
        )
      WHEN LOWER(r.env) = 'test'
        AND TRIM(COALESCE(r.team, '')) = ''
        AND b.days_billed >= forgotten_test_min_days
        THEN FORMAT(
          'Test resource has no owner team and stayed billed for %d days (%s to %s, $%.2f total).',
          b.days_billed, CAST(b.first_seen AS STRING), CAST(b.last_seen AS STRING), b.total_cost_usd
        )
      WHEN r.service = 'BigQuery'
        AND b.first_seen > h.history_start
        THEN FORMAT(
          'New BigQuery spend line first appeared on %s (after history start %s), costing $%.2f over %d days through %s.',
          CAST(b.first_seen AS STRING), CAST(h.history_start AS STRING),
          b.total_cost_usd, b.days_billed, CAST(b.last_seen AS STRING)
        )
      ELSE NULL
    END AS reason
  FROM `${PROJECT_ID}.${DATASET}.resources` r
  JOIN billing_agg b
    ON r.resource_id = b.resource_id
  CROSS JOIN history_bounds h
)
SELECT
  resource_id,
  leak_type,
  monthly_usd,
  service,
  team,
  env,
  first_seen,
  last_seen,
  days_billed,
  reason
FROM evaluated
WHERE leak_type IS NOT NULL
ORDER BY monthly_usd DESC, resource_id ASC;
