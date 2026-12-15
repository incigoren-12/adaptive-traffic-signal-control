-- Runs once, when the ClickHouse volume is empty. After changing this file:
--   docker compose down -v && docker compose up -d     (deletes all stored data)
--
-- Each topic has three objects:
--   <name>_queue  Kafka engine table: reads the topic, stores nothing
--   <name>        MergeTree table: keeps the rows, query this one
--   <name>_mv     materialized view: moves rows from the queue into the table
--
-- {kafka_bootstrap} and {topic_*} are filled in from .env (see config.d/project.xml).
-- kafka_flush_interval_ms = 1000: new rows become visible about every second.
-- kafka_handle_error_mode = 'stream': a broken message is skipped instead of blocking the topic.
-- The *_at columns are the *_at_ms values as real timestamps, for Grafana's time axis.

-- ---------- traffic.raw: one measurement per junction and simulated second ----------
CREATE TABLE raw_queue
(
    run_id String, tls_id String, sim_time Float64, event_ts_ms Int64,
    queue_len Int32, waiting_time Float64, mean_speed Float64, occupancy Float64,
    vehicle_count Int32, active_plan String, produced_at_ms Int64
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '{kafka_bootstrap}', kafka_topic_list = '{topic_raw}',
         kafka_group_name = 'clickhouse_raw', kafka_format = 'JSONEachRow',
         kafka_flush_interval_ms = 1000, kafka_handle_error_mode = 'stream';

CREATE TABLE raw
(
    run_id LowCardinality(String), tls_id LowCardinality(String), sim_time Float64, event_ts_ms Int64,
    queue_len Int32, waiting_time Float64, mean_speed Float64, occupancy Float64,
    vehicle_count Int32, active_plan LowCardinality(String), produced_at_ms Int64,
    produced_at DateTime64(3) MATERIALIZED fromUnixTimestamp64Milli(produced_at_ms)
)
ENGINE = MergeTree
ORDER BY (run_id, tls_id, sim_time);

CREATE MATERIALIZED VIEW raw_mv TO raw AS
SELECT run_id, tls_id, sim_time, event_ts_ms, queue_len, waiting_time, mean_speed, occupancy,
       vehicle_count, active_plan, produced_at_ms
FROM raw_queue
WHERE length(_error) = 0;

-- ---------- traffic.metrics: 30 s window averages from Spark ----------
CREATE TABLE metrics_queue
(
    run_id String, tls_id String, window_start Float64, window_end Float64,
    avg_queue Float64, avg_wait Float64, avg_speed Float64, avg_occupancy Float64,
    max_produced_at_ms Int64, computed_at_ms Int64
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '{kafka_bootstrap}', kafka_topic_list = '{topic_metrics}',
         kafka_group_name = 'clickhouse_metrics', kafka_format = 'JSONEachRow',
         kafka_flush_interval_ms = 1000, kafka_handle_error_mode = 'stream';

CREATE TABLE metrics
(
    run_id LowCardinality(String), tls_id LowCardinality(String), window_start Float64, window_end Float64,
    avg_queue Float64, avg_wait Float64, avg_speed Float64, avg_occupancy Float64,
    max_produced_at_ms Int64, computed_at_ms Int64,
    computed_at DateTime64(3) MATERIALIZED fromUnixTimestamp64Milli(computed_at_ms)
)
ENGINE = MergeTree
ORDER BY (run_id, tls_id, window_start);

CREATE MATERIALIZED VIEW metrics_mv TO metrics AS
SELECT run_id, tls_id, window_start, window_end, avg_queue, avg_wait, avg_speed, avg_occupancy,
       max_produced_at_ms, computed_at_ms
FROM metrics_queue
WHERE length(_error) = 0;

-- ---------- traffic.control: plan change commands from decision_service ----------
CREATE TABLE control_queue
(
    run_id String, tls_id String, new_plan String, reason String,
    source_produced_at_ms Int64, decided_at_ms Int64
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '{kafka_bootstrap}', kafka_topic_list = '{topic_control}',
         kafka_group_name = 'clickhouse_control', kafka_format = 'JSONEachRow',
         kafka_flush_interval_ms = 1000, kafka_handle_error_mode = 'stream';

CREATE TABLE control
(
    run_id LowCardinality(String), tls_id LowCardinality(String), new_plan LowCardinality(String), reason String,
    source_produced_at_ms Int64, decided_at_ms Int64,
    decided_at DateTime64(3) MATERIALIZED fromUnixTimestamp64Milli(decided_at_ms)
)
ENGINE = MergeTree
ORDER BY (run_id, tls_id, decided_at_ms);

CREATE MATERIALIZED VIEW control_mv TO control AS
SELECT run_id, tls_id, new_plan, reason, source_produced_at_ms, decided_at_ms
FROM control_queue
WHERE length(_error) = 0;

-- ---------- traffic.events: moment a command was applied in SUMO ----------
CREATE TABLE events_queue
(
    run_id String, tls_id String, applied_plan String, sim_time Float64,
    source_produced_at_ms Int64, applied_at_ms Int64
)
ENGINE = Kafka
SETTINGS kafka_broker_list = '{kafka_bootstrap}', kafka_topic_list = '{topic_events}',
         kafka_group_name = 'clickhouse_events', kafka_format = 'JSONEachRow',
         kafka_flush_interval_ms = 1000, kafka_handle_error_mode = 'stream';

CREATE TABLE events
(
    run_id LowCardinality(String), tls_id LowCardinality(String), applied_plan LowCardinality(String), sim_time Float64,
    source_produced_at_ms Int64, applied_at_ms Int64,
    applied_at DateTime64(3) MATERIALIZED fromUnixTimestamp64Milli(applied_at_ms)
)
ENGINE = MergeTree
ORDER BY (run_id, tls_id, applied_at_ms);

CREATE MATERIALIZED VIEW events_mv TO events AS
SELECT run_id, tls_id, applied_plan, sim_time, source_produced_at_ms, applied_at_ms
FROM events_queue
WHERE length(_error) = 0;

-- ---------- End-to-end latency: last measurement in the window -> plan applied ----------
CREATE VIEW latency AS
SELECT run_id, tls_id, applied_plan, sim_time, applied_at,
       applied_at_ms - source_produced_at_ms AS latency_ms
FROM events;
