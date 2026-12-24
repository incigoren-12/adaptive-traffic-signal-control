"""experiments/analyze.py without Docker:  .venv/bin/python -m pytest experiments

The ClickHouse queries run against the real schema (clickhouse/init/01_schema.sql) in
chDB, an in-process ClickHouse; those tests are skipped when chdb is not installed.
"""
import io
import math
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import analyze  # noqa: E402

SCHEMA = analyze.ROOT / "clickhouse" / "init" / "01_schema.sql"


def tripinfo(path, trips):
    """Writes a tripinfo.xml; each trip: (depart, arrival, duration, routeLength, waitingTime, waitingCount, departDelay)."""
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<tripinfos>"]
    for i, (dep, arr, dur, length, wait, count, delay) in enumerate(trips):
        lines.append(f'    <tripinfo id="v{i}" depart="{dep:.2f}" arrival="{arr:.2f}" duration="{dur:.2f}" '
                     f'routeLength="{length:.2f}" waitingTime="{wait:.2f}" waitingCount="{count}" '
                     f'departDelay="{delay:.2f}" vaporized=""/>')
    lines.append("</tripinfos>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def test_trip_metrics_leave_out_warmup_and_handle_unfinished(tmp_path):
    f = tmp_path / "tripinfo.xml"
    tripinfo(f, [
        (100, 250, 150, 1500, 99, 9, 9),     # warm-up departure and arrival: not counted at all
        (200, 400, 200, 2000, 99, 9, 9),     # warm-up departure, arrives after it: throughput only
        (300, 400, 100, 1000, 10, 1, 2),     # measured, completed: 10 m/s
        (500, 700, 200, 1000, 30, 3, 4),     # measured, completed: 5 m/s
        (3000, -1, 600, 1200, 80, 5, 60),    # measured, still driving at the end
    ])
    m = analyze.trip_metrics(f, warmup=300)
    assert m["vehicles"] == 3 and m["unfinished"] == 1
    assert m["throughput"] == 3                         # arrivals at 400, 400 and 700
    assert m["mean_duration_s"] == pytest.approx(150)   # completed only
    assert m["mean_speed_ms"] == pytest.approx(7.5)     # (10 + 5) / 2, completed only
    assert m["mean_waiting_s"] == pytest.approx(40)     # (10 + 30 + 80) / 3, unfinished included
    assert m["mean_stops"] == pytest.approx(3)
    assert m["mean_depart_delay_s"] == pytest.approx(22)


def test_run_names(tmp_path):
    for name in ["lane_closure_adaptive_s2", "normal_fixed_s1", "normal_high_s1", "fake_run_s1", "probe"]:
        tripinfo(tmp_path / name / "tripinfo.xml", [])
    runs = analyze.find_runs(tmp_path)
    assert runs == {"lane_closure_adaptive_s2": ("lane_closure", "adaptive", 2), "normal_fixed_s1": ("normal", "fixed", 1)}


def test_improvement_is_positive_when_adaptive_is_better():
    runs = pd.DataFrame([
        {"scenario": "surge", "mode": "fixed", "seed": s, "mean_waiting_s": w, "throughput": t}
        for s, w, t in [(1, 100, 900), (2, 120, 1000), (3, 110, 1100)]
    ] + [
        {"scenario": "surge", "mode": "adaptive", "seed": s, "mean_waiting_s": w, "throughput": t}
        for s, w, t in [(1, 50, 1100), (2, 60, 1100), (3, 55, 1100)]
    ])
    s = analyze.summarize(runs).set_index("metric")
    wait, tp = s.loc["mean_waiting_s"], s.loc["throughput"]
    assert wait["fixed_mean"] == pytest.approx(110) and wait["fixed_std"] == pytest.approx(10)  # sample std
    assert wait["improvement_pct"] == pytest.approx(50)                    # lower is better
    assert tp["improvement_pct"] == pytest.approx(10)                      # higher is better
    assert wait["fixed_n"] == wait["adaptive_n"] == 3


def test_main_writes_every_output_without_clickhouse(tmp_path):
    for scenario in ["normal", "surge"]:
        for mode, wait in [("fixed", 40), ("adaptive", 20)]:
            for seed in (1, 2):
                tripinfo(tmp_path / f"{scenario}_{mode}_s{seed}" / "tripinfo.xml",
                         [(400, 600, 200, 2000, wait + seed, 2, 1), (500, 900, 400, 2000, wait, 4, 1)])
    analyze.main(["--results", str(tmp_path), "--no-clickhouse"])
    summary = pd.read_csv(tmp_path / "summary.csv")
    assert set(summary["scenario"]) == {"normal", "surge"}
    assert (tmp_path / "runs.csv").exists() and (tmp_path / "tables.md").exists()
    assert "| Bekleme süresi (araç başına) | sn |" in (tmp_path / "tables.md").read_text(encoding="utf-8")
    assert len(list((tmp_path / "figures").glob("*.png"))) == 5  # avg_queue needs ClickHouse


# ---------------------------------------------------------------- ClickHouse queries

@pytest.fixture
def chdb_query():
    """query(sql) -> DataFrame on the project's tables (no Kafka engine), in chDB."""
    session = pytest.importorskip("chdb.session")
    s = session.Session()
    for stmt in SCHEMA.read_text(encoding="utf-8").split(";"):
        stmt = re.sub(r"^\s*--.*$", "", stmt, flags=re.M).strip()
        if re.match(r"CREATE TABLE (raw|metrics|control|events)\s*\(", stmt) or stmt.startswith("CREATE VIEW latency"):
            s.query(stmt)
    yield (lambda sql: _to_df(s.query(sql, "JSONEachRow").bytes().decode())), s


def _to_df(text):
    return pd.read_json(io.StringIO(text), lines=True) if text.strip() else pd.DataFrame()


def insert_raw(s, run_id, tls_id, sim_times, start_ms=1_000_000, step_ms=100):
    rows = ", ".join(f"('{run_id}', '{tls_id}', {t}, {start_ms + int(t * 1000)}, 1, 1.0, 1.0, 0.1, 1, 'fixed', "
                     f"{start_ms + int(t * step_ms)})" for t in sim_times)
    s.query("INSERT INTO raw (run_id, tls_id, sim_time, event_ts_ms, queue_len, waiting_time, mean_speed, "
            f"occupancy, vehicle_count, active_plan, produced_at_ms) VALUES {rows}")


def test_clickhouse_metrics(chdb_query):
    query, s = chdb_query
    run = "surge_adaptive_s1"
    sim = [t for t in range(0, 600) if t not in (100, 101, 102)]  # 3 messages of J1 lost
    insert_raw(s, run, "J1", sim)
    insert_raw(s, run, "J2", range(0, 600))
    insert_raw(s, "surge_fixed_s1", "J1", list(range(0, 10)) * 2)  # same run_id run twice
    s.query(f"""INSERT INTO metrics (run_id, tls_id, window_start, window_end, avg_queue, avg_wait, avg_speed,
                avg_occupancy, max_produced_at_ms, computed_at_ms) VALUES
                ('{run}', 'J1', 270, 300, 100, 0, 0, 0, 0, 0),
                ('{run}', 'J1', 300, 330, 4, 0, 0, 0, 0, 0),
                ('{run}', 'J2', 300, 330, 6, 0, 0, 0, 0, 0)""")
    s.query(f"""INSERT INTO events (run_id, tls_id, applied_plan, sim_time, source_produced_at_ms, applied_at_ms) VALUES
                ('{run}', 'J1', 'high', 400, 1000, 3000), ('{run}', 'J1', 'medium', 800, 1000, 2000),
                ('{run}', 'J2', 'high', 400, 1000, 6000)""")

    per_run, gaps = analyze.clickhouse_metrics(query, [run, "surge_fixed_s1"], warmup=300)
    r = per_run.loc[run]
    assert r["avg_queue"] == pytest.approx(5)              # warm-up window (avg_queue 100) left out
    assert r["commands_applied"] == 3
    assert r["latency_p50_ms"] == pytest.approx(2000)      # latencies 1000, 2000, 5000
    assert r["latency_max_ms"] == pytest.approx(5000)
    assert r["max_gap_ms"] == pytest.approx(400)           # J1: sim 99 -> 103 = 4 steps of 100 ms
    assert r["duplicates"] == 0
    j1 = gaps[(gaps["run_id"] == run) & (gaps["tls_id"] == "J1")].iloc[0]
    assert j1["max_sim_gap_s"] == pytest.approx(4) and j1["messages"] == 597
    assert per_run.loc["surge_fixed_s1", "duplicates"] == 10
    assert math.isnan(per_run.loc["surge_fixed_s1", "latency_p50_ms"])  # fixed mode applies no command


def test_spark_rate(tmp_path):
    f = tmp_path / "spark_progress.jsonl"
    f.write_text("\n".join([
        '{"logged_at_ms": 500, "processedRowsPerSecond": 999}',
        '{"logged_at_ms": 1500, "processedRowsPerSecond": 10}',
        '{"logged_at_ms": 2500, "processedRowsPerSecond": 30}',
    ]), encoding="utf-8")
    spans = pd.DataFrame({"first_ms": [1000], "last_ms": [3000]}, index=["normal_fixed_s1"])
    assert analyze.spark_rate(f, spans)["normal_fixed_s1"] == pytest.approx(20)


def test_main_with_runs_missing_from_clickhouse(tmp_path, chdb_query, monkeypatch, capsys):
    query, _ = chdb_query  # empty tables
    monkeypatch.setattr(analyze, "clickhouse_query", lambda: query)
    tripinfo(tmp_path / "normal_fixed_s1" / "tripinfo.xml", [(400, 600, 200, 2000, 10, 1, 1)])
    analyze.main(["--results", str(tmp_path)])
    assert "not in ClickHouse: normal_fixed_s1" in capsys.readouterr().out
    assert (tmp_path / "summary.csv").exists()
