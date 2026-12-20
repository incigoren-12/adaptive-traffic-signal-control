"""Measures the thresholds of config/thresholds.yaml instead of guessing them.

Runs the S1 normal scenario with the fixed plan (no Kafka), builds the same 30 s windows
as Spark, drops the warm-up, and prints percentiles over all junctions and windows:
the 60th percentile is the medium threshold, the 85th the high threshold.
The thresholds say when ONE junction is busy; with scope corridor the busiest junction
then decides for the whole street.

    .venv/bin/python services/decision_service/calibrate.py            # seeds 1, 2, 3
    .venv/bin/python services/decision_service/calibrate.py --seeds 1
"""
import argparse
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "sumo_runner"))
import runner  # noqa: E402

WINDOW_S = 30
WARMUP_S = 300
FIELDS = {"queue": "queue_len", "occupancy": "occupancy"}


def windows(scenario, seed, cfg):
    """30 s window averages per junction, like the Spark job (window = floor(sim_time / 30))."""
    rows = defaultdict(list)
    topics = {"raw": "raw", "control": "control", "events": "events"}

    def publish(topic, tls_id, msg):
        if topic == "raw":
            rows[(tls_id, int(msg["sim_time"] // WINDOW_S) * WINDOW_S)].append(msg)

    runner.Runner(cfg, scenario, "fixed", seed, 0, f"calibrate_{scenario}_s{seed}", publish, lambda: [],
                  topics, log=lambda *_: None).run()
    for (tls_id, start), msgs in rows.items():
        if start >= WARMUP_S and len(msgs) == WINDOW_S:  # full windows after the warm-up
            yield {name: statistics.mean(m[field] for m in msgs) for name, field in FIELDS.items()}


def percentile(values, p):
    """Linear interpolation between the closest ranks (same as numpy's default)."""
    values = sorted(values)
    pos = (len(values) - 1) * p / 100
    low = int(pos)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (pos - low)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--scenario", default="normal")
    p.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    p.add_argument("--medium", type=float, default=60, help="percentile for medium_up")
    p.add_argument("--high", type=float, default=85, help="percentile for high_up")
    a = p.parse_args()

    cfg = yaml.safe_load((ROOT / "config" / "network.yaml").read_text(encoding="utf-8"))
    samples = [w for seed in a.seeds for w in windows(a.scenario, seed, cfg)]
    print(f"{a.scenario}, fixed plan, seeds {a.seeds}: {len(samples)} windows "
          f"({len(cfg['junctions'])} junctions, warm-up {WARMUP_S} s left out)\n")
    print("Put these into config/thresholds.yaml:")
    for level, pct in (("medium_up", a.medium), ("high_up", a.high)):
        q = percentile([s["queue"] for s in samples], pct)
        o = percentile([s["occupancy"] for s in samples], pct)
        print(f"{level}: {{queue: {q:.1f}, occupancy: {o:.2f}}}   # {pct:g}th percentile")


if __name__ == "__main__":
    main()
