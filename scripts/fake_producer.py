"""Writes fake traffic.raw messages (same format as sumo_runner) until the real one is ready.

Run from your computer:  python scripts/fake_producer.py   (settings come from .env)
"""
import json, os, random, time
from confluent_kafka import Producer
from dotenv import load_dotenv

load_dotenv()
producer = Producer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP_HOST"]})
topic, run_id = os.environ["TOPIC_RAW"], os.environ["FAKE_RUN_ID"]
tls_ids = os.environ["FAKE_TLS_IDS"].split(",")
speed = float(os.environ["SIM_SPEED"])
start_ms = int(time.time() * 1000)

for sim_time in range(int(os.environ["FAKE_DURATION_S"])):
    for tls_id in tls_ids:
        queue = max(0, int(8 + 6 * random.gauss(0, 1)))
        msg = {"run_id": run_id, "tls_id": tls_id, "sim_time": float(sim_time),
               "event_ts_ms": start_ms + sim_time * 1000, "queue_len": queue,
               "waiting_time": round(queue * random.uniform(10, 20), 1),
               "mean_speed": round(random.uniform(2, 12), 1), "occupancy": round(min(1.0, queue / 30), 2),
               "vehicle_count": queue + random.randint(0, 10), "active_plan": "fixed",
               "produced_at_ms": int(time.time() * 1000)}
        producer.produce(topic, key=tls_id, value=json.dumps(msg))
    producer.poll(0)
    time.sleep(1 / speed)
producer.flush()
print(f"{int(os.environ['FAKE_DURATION_S']) * len(tls_ids)} messages sent to {topic}")
