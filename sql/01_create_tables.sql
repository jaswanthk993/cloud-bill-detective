-- Step 1: Create partitioned and clustered billing table plus resources table.
-- Replace ${PROJECT_ID} and ${DATASET} before running in BigQuery.

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.${DATASET}.billing` (
  usage_date DATE,
  service STRING,
  sku STRING,
  resource_id STRING,
  team STRING,
  env STRING,
  cost_usd FLOAT64
)
PARTITION BY usage_date
CLUSTER BY service, resource_id;

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.${DATASET}.resources` (
  resource_id STRING,
  service STRING,
  team STRING,
  env STRING,
  avg_cpu_pct FLOAT64,
  attached STRING,
  min_instances INT64,
  requests_per_day INT64
);
