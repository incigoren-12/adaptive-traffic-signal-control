"""decision_service: traffic.metrics -> density level -> traffic.control.

Reads the 30 s window averages written by Spark, decides a plan per junction with
decider.Decider (thresholds in config/thresholds.yaml) and sends a command only when
the plan changes. sumo_runner applies it and reports it on traffic.events.

Settings come from .env (KAFKA_BOOTSTRAP, TOPIC_METRICS, TOPIC_CONTROL). On your own computer:

    python services/decision_service/service.py --bootstrap localhost:29092
"""
import argparse
import json
import os
import time
from pathlib import Path

import yaml
from confluent_kafka import Consumer, Producer

from decider import Decider


def find_root():
    """Project root: the folder that holds config/ (repo root, or /app in Docker)."""
    for folder in Path(__file__).resolve().parents:
        if (folder / "config" / "thresholds.yaml").exists():
            return folder
    raise SystemExit("config/thresholds.yaml not found")


def load_decider(root):
    """Decider built from config/network.yaml and config/thresholds.yaml."""
    net = yaml.safe_load((root / "config" / "network.yaml").read_text(encoding="utf-8"))
    thresholds = yaml.safe_load((root / "config" / "thresholds.yaml").read_text(encoding="utf-8"))
    return Decider(thresholds, net["plans"], net["default_plan"], net["junctions"]), thresholds


def main():
    env = os.environ.get
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bootstrap", default=env("KAFKA_BOOTSTRAP"))
    a = p.parse_args()
    if not a.bootstrap:
        raise SystemExit("--bootstrap or KAFKA_BOOTSTRAP is missing")
    topic_in, topic_out = env("TOPIC_METRICS", "traffic.metrics"), env("TOPIC_CONTROL", "traffic.control")

    decider, thresholds = load_decider(find_root())

    producer = Producer({"bootstrap.servers": a.bootstrap, "linger.ms": 0})
    # "latest": after a restart, windows of finished runs are not decided again
    consumer = Consumer({"bootstrap.servers": a.bootstrap, "group.id": "decision_service",
                         "auto.offset.reset": "latest", "enable.auto.commit": True})
    consumer.subscribe([topic_in])
    print(f"decision_service: {topic_in} -> {topic_out}, scope={thresholds['scope']}, "
          f"consecutive_windows={thresholds['consecutive_windows']}", flush=True)
    try:
        while True:
            m = consumer.poll(1.0)
            if m is None:
                producer.poll(0)
                continue
            if m.error():
                print(f"Kafka error: {m.error()}", flush=True)
                continue
            try:
                metrics = json.loads(m.value())
                commands = decider.on_metrics(metrics, int(time.time() * 1000))
            except (ValueError, TypeError, KeyError) as err:
                print(f"skipped broken metrics message ({err}): {m.value()!r}", flush=True)
                continue
            for cmd in commands:
                producer.produce(topic_out, key=cmd["tls_id"], value=json.dumps(cmd))
                print(f"{cmd['run_id']} {cmd['tls_id']} window {metrics['window_start']:.0f}: {cmd['reason']}",
                      flush=True)
            producer.poll(0)
    except KeyboardInterrupt:
        pass
    finally:
        producer.flush(10)
        consumer.close()


if __name__ == "__main__":
    main()
