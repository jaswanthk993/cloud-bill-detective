-- Step 3: Flag cost spikes from the BQML ARIMA_PLUS model.

CREATE OR REPLACE TABLE `${PROJECT_ID}.${DATASET}.cost_anomalies` AS
SELECT
  service,
  DATE(usage_date) AS usage_date,
  ROUND(daily_cost_usd, 2) AS daily_cost_usd,
  is_anomaly,
  ROUND(lower_bound, 2) AS lower_bound_usd,
  ROUND(upper_bound, 2) AS upper_bound_usd,
  ROUND(anomaly_probability, 4) AS anomaly_probability
FROM ML.DETECT_ANOMALIES(
  MODEL `${PROJECT_ID}.${DATASET}.billing_forecast_model`,
  STRUCT(0.95 AS anomaly_prob_threshold)
)
WHERE is_anomaly = TRUE
ORDER BY usage_date DESC, anomaly_probability DESC;
