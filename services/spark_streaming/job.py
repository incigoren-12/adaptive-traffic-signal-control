"""Spark Structured Streaming job: traffic.raw -> 30 s window averages -> traffic.metrics.

It only measures. Density levels and signal plans are decided in decision_service.
All settings come from environment variables (.env).

Event time
----------
event_ts_ms = run start + simulated seconds, so with SIM_SPEED=10 it runs 10x faster than
the clock. After one run the watermark would be far in the future and Spark would drop the
whole next run as "late". We therefore rebuild the run start from the message
(event_ts_ms - sim_time) and let event time advance at real speed (sim_time / SIM_SPEED).
A 30 s simulation window is then 30 / SIM_SPEED real seconds. The run start is rounded up to
a window boundary, so windows always cover sim_time 0-30, 30-60, ... for every run and seed.
"""
import json
import os
import time

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

KAFKA_BOOTSTRAP = os.environ["KAFKA_BOOTSTRAP"]
TOPIC_RAW = os.environ["TOPIC_RAW"]
TOPIC_METRICS = os.environ["TOPIC_METRICS"]
WINDOW_SECONDS = int(os.environ["WINDOW_SECONDS"])
WATERMARK_SECONDS = int(os.environ["WATERMARK_SECONDS"])
TRIGGER_SECONDS = int(os.environ["TRIGGER_SECONDS"])
PROGRESS_SECONDS = int(os.environ["PROGRESS_SECONDS"])
SIM_SPEED = float(os.environ["SIM_SPEED"])
CHECKPOINT_DIR = os.environ["SPARK_CHECKPOINT_DIR"]
PROGRESS_FILE = os.environ["SPARK_PROGRESS_FILE"]

RAW_SCHEMA = """
    run_id STRING, tls_id STRING, sim_time DOUBLE, event_ts_ms BIGINT,
    queue_len INT, waiting_time DOUBLE, mean_speed DOUBLE, occupancy DOUBLE,
    vehicle_count INT, active_plan STRING, produced_at_ms BIGINT
"""


def read_raw(spark):
    """Read traffic.raw and turn each JSON message into columns; skip broken messages."""
    return (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", KAFKA_BOOTSTRAP)
        .option("subscribe", TOPIC_RAW)
        .option("startingOffsets", "earliest")
        .option("failOnDataLoss", "false")
        .load()
        .select(F.from_json(F.col("value").cast("string"), RAW_SCHEMA).alias("m"))
        .select("m.*")
        .dropna(subset=["run_id", "tls_id", "sim_time", "event_ts_ms", "produced_at_ms"])
    )


def add_event_time(raw, window_ms):
    """Add event_time (see module docstring) and the window start in simulation seconds."""
    run_start_ms = F.col("event_ts_ms") - F.round(F.col("sim_time") * 1000)
    aligned_start_ms = F.ceil(run_start_ms / window_ms) * window_ms
    event_ms = aligned_start_ms + F.floor(F.col("sim_time") * 1000 / SIM_SPEED)
    return raw.withColumn(
        "event_time", F.timestamp_millis(event_ms.cast("long"))
    ).withColumn(
        "window_start", F.floor(F.col("sim_time") / WINDOW_SECONDS) * WINDOW_SECONDS
    )


def aggregate(events, window_ms, watermark_ms):
    """One row per run, junction and window, emitted once when the window closes."""
    return (
        events.withWatermark("event_time", f"{watermark_ms} milliseconds")
        .groupBy(
            F.window("event_time", f"{window_ms} milliseconds"),
            "run_id", "tls_id", "window_start",
        )
        .agg(
            F.avg("queue_len").alias("avg_queue"),
            F.avg("waiting_time").alias("avg_wait"),
            F.avg("mean_speed").alias("avg_speed"),
            F.avg("occupancy").alias("avg_occupancy"),
            F.max("produced_at_ms").alias("max_produced_at_ms"),
        )
    )


def to_kafka_rows(metrics):
    """Build the traffic.metrics message; key = junction, so its windows stay in order."""
    # The clock is read when the row is written; current_timestamp() would give batch start
    now_ms = F.expr("CAST(reflect('java.lang.System', 'currentTimeMillis') AS BIGINT)")
    return metrics.select(
        F.col("tls_id").alias("key"),
        F.to_json(F.struct(
            "run_id", "tls_id",
            F.col("window_start").cast("double").alias("window_start"),
            (F.col("window_start") + WINDOW_SECONDS).cast("double").alias("window_end"),
            F.round("avg_queue", 3).alias("avg_queue"),
            F.round("avg_wait", 3).alias("avg_wait"),
            F.round("avg_speed", 3).alias("avg_speed"),
            F.round("avg_occupancy", 4).alias("avg_occupancy"),
            "max_produced_at_ms",
            now_ms.alias("computed_at_ms"),
        )).alias("value"),
    )


def log_progress(query):
    """Append Spark's throughput to a JSON-lines file until the query stops."""
    os.makedirs(os.path.dirname(PROGRESS_FILE), exist_ok=True)
    while not query.awaitTermination(PROGRESS_SECONDS):
        progress = query.lastProgress
        if not progress:
            continue
        line = {
            "logged_at_ms": int(time.time() * 1000),
            "batch_id": progress["batchId"],
            "input_rows": progress["numInputRows"],
            "inputRowsPerSecond": progress["inputRowsPerSecond"],
            "processedRowsPerSecond": progress["processedRowsPerSecond"],
        }
        with open(PROGRESS_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")


def main():
    window_ms = round(WINDOW_SECONDS * 1000 / SIM_SPEED)
    watermark_ms = round(WATERMARK_SECONDS * 1000 / SIM_SPEED)

    spark = SparkSession.builder.appName("traffic-metrics").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")

    events = add_event_time(read_raw(spark), window_ms)
    query = (
        to_kafka_rows(aggregate(events, window_ms, watermark_ms))
        .writeStream.format("kafka")
        .option("kafka.bootstrap.servers", KAFKA_BOOTSTRAP)
        .option("topic", TOPIC_METRICS)
        .option("checkpointLocation", CHECKPOINT_DIR)
        .outputMode("append")
        .trigger(processingTime=f"{TRIGGER_SECONDS} seconds")
        .start()
    )
    log_progress(query)


if __name__ == "__main__":
    main()
