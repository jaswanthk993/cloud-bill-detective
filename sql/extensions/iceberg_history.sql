-- Planned extension: BigQuery Iceberg table for long-term billing history.
-- Requires a Cloud Resource Connection (${CONNECTION_ID}) and GCS bucket (${BUCKET_URI}).

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.${DATASET}.billing_iceberg_history` (
  usage_date DATE,
  service STRING,
  sku STRING,
  resource_id STRING,
  team STRING,
  env STRING,
  cost_usd FLOAT64
)
WITH CONNECTION `${PROJECT_ID}.${REGION}.${CONNECTION_ID}`
OPTIONS (
  file_format = 'PARQUET',
  table_format = 'ICEBERG',
  storage_uri = '${BUCKET_URI}/billing_iceberg_history'
);
