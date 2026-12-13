-- Step 2: Train BQML ARIMA_PLUS model per service and materialize 30-day forecast.

CREATE OR REPLACE MODEL `${PROJECT_ID}.${DATASET}.billing_forecast_model`
OPTIONS(
  model_type = 'ARIMA_PLUS',
  time_series_timestamp_col = 'usage_date',
  time_series_data_col = 'daily_cost_usd',
  time_series_id_col = 'service',
  auto_arima = TRUE,
  data_frequency = 'DAILY',
  decompose_time_series = TRUE
) AS
SELECT
  usage_date,
  service,
  SUM(cost_usd) AS daily_cost_usd
FROM `${PROJECT_ID}.${DATASET}.billing`
GROUP BY usage_date, service;

CREATE OR REPLACE TABLE `${PROJECT_ID}.${DATASET}.forecast_30d` AS
SELECT
  service,
  DATE(forecast_timestamp) AS forecast_date,
  ROUND(forecast_value, 2) AS predicted_cost_usd,
  ROUND(prediction_interval_lower_bound, 2) AS lower_bound_usd,
  ROUND(prediction_interval_upper_bound, 2) AS upper_bound_usd
FROM ML.FORECAST(
  MODEL `${PROJECT_ID}.${DATASET}.billing_forecast_model`,
  STRUCT(30 AS horizon, 0.95 AS confidence_level)
);
