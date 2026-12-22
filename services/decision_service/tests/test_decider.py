"""Run from the repo root:  python -m pytest services/decision_service"""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parents[1]))
from decider import Decider  # noqa: E402

ROOT = Path(__file__).parents[3]
NET = yaml.safe_load((ROOT / "config" / "network.yaml").read_text(encoding="utf-8"))
JUNCTIONS = list(NET["junctions"])
# Round numbers so the cases are easy to follow; the project values are in config/thresholds.yaml
CFG = {"medium_up": {"queue": 8, "occupancy": 0.30}, "high_up": {"queue": 15, "occupancy": 0.50},
       "down_ratio": 0.8, "consecutive_windows": 3, "min_control_interval_s": 120,
       "scope": "junction", "plans": {"low": "low", "medium": "medium", "high": "high"}}

LOW, MED, HIGH = 2, 10, 20  # queue values for each level (occupancy stays low)


def window(start, queue, occ=0.05, tls="J1", run="r1"):
    return {"run_id": run, "tls_id": tls, "window_start": float(start), "window_end": float(start + 30),
            "avg_queue": float(queue), "avg_wait": 0.0, "avg_speed": 0.0, "avg_occupancy": occ,
            "max_produced_at_ms": 1000 + start, "computed_at_ms": 0}


def make(**changes):
    return Decider({**CFG, **changes}, NET["plans"], NET["default_plan"], JUNCTIONS)


def plans(decider, queues, start=0, **kw):
    """One window per queue value; returns the new plan per window (None = no command)."""
    out = []
    for i, q in enumerate(queues):
        cmds = decider.on_metrics(window(start + 30 * i, q, **kw), now_ms=5)
        assert len(cmds) <= 1
        out.append(cmds[0]["new_plan"] if cmds else None)
    return out


def test_below_the_threshold_stays_low():
    assert plans(make(), [LOW] * 4) == [None, None, "low", None]


def test_above_the_threshold_goes_up():
    assert plans(make(), [MED] * 3) == [None, None, "medium"]
    assert plans(make(), [HIGH] * 3) == [None, None, "high"]


def test_any_metric_is_enough():
    d = make()
    for i in range(3):
        cmds = d.on_metrics(window(30 * i, queue=LOW, occ=0.55), now_ms=0)
    assert cmds[0]["new_plan"] == "high"


def test_start_counts_as_medium():
    # the fixed plan has the medium cycle: 7 is below 8 but not below 0.8 x 8, so medium
    assert plans(make(), [7] * 3) == [None, None, "medium"]


def test_consecutive_windows_are_needed():
    # two high windows, then one low one: the count starts again
    assert plans(make(), [HIGH, HIGH, LOW, HIGH, HIGH, HIGH]) == [None] * 5 + ["high"]


def test_mixed_windows_on_the_same_side_count_together():
    # from the start (medium level): medium, high, medium are all "at least medium"
    assert plans(make(), [MED, HIGH, MED]) == [None, None, "medium"]
    d = make(min_control_interval_s=0)
    plans(d, [HIGH] * 3)
    # from high: low, medium, low are all below high; the closest one (medium) wins
    assert plans(d, [LOW, MED, LOW], start=90) == [None, None, "medium"]


def test_a_missing_window_starts_the_count_again():
    d = make()
    d.on_metrics(window(0, HIGH), 0)
    d.on_metrics(window(30, HIGH), 0)
    assert d.on_metrics(window(90, HIGH), 0) == []  # window 60 never came
    assert d.on_metrics(window(120, HIGH), 0) == []
    assert d.on_metrics(window(150, HIGH), 0)[0]["new_plan"] == "high"


def test_hysteresis_needs_every_metric_below_80_percent():
    d = make(min_control_interval_s=0)
    assert plans(d, [MED] * 3) == [None, None, "medium"]
    # 7 is below the 8 threshold but above 0.8 x 8 = 6.4: still medium
    assert plans(d, [7] * 4, start=90) == [None] * 4
    assert plans(d, [6] * 3, start=210) == [None, None, "low"]


def test_min_control_interval():
    d = make(min_control_interval_s=120)
    assert plans(d, [HIGH] * 3) == [None, None, "high"]  # changed at window_end 90
    # low is confirmed at window_end 180, but the next change is allowed from 210
    assert plans(d, [LOW] * 5, start=90) == [None, None, None, "low", None]


def test_junctions_are_independent():
    d = make()
    for i in range(3):
        j1 = d.on_metrics(window(30 * i, HIGH, tls="J1"), 0)
        j2 = d.on_metrics(window(30 * i, LOW, tls="J2"), 0)
    assert [c["new_plan"] for c in j1] == ["high"] and [c["tls_id"] for c in j1] == ["J1"]
    assert [c["new_plan"] for c in j2] == ["low"] and [c["tls_id"] for c in j2] == ["J2"]


def test_runs_are_independent():
    d = make()
    plans(d, [HIGH] * 3, run="r1")
    assert plans(d, [HIGH] * 3, run="r2") == [None, None, "high"]


def test_old_or_repeated_windows_are_ignored():
    d = make()
    plans(d, [HIGH] * 3)
    assert d.on_metrics(window(30, LOW), 0) == []
    assert d.on_metrics(window(60, LOW), 0) == []


def test_command_matches_the_control_schema():
    d = make()
    plans(d, [HIGH] * 2)
    (cmd,) = d.on_metrics(window(60, HIGH, occ=0.4), now_ms=777)
    assert cmd == {"run_id": "r1", "tls_id": "J1", "new_plan": "high",
                   "reason": "HIGH x3: queue=20.00, occupancy=0.40: fixed -> high",
                   "source_produced_at_ms": 1060, "decided_at_ms": 777}


# ------------------------------------------------------------ corridor

def corridor_window(start, queues, run="r1"):
    return [window(start, q, tls=j, run=run) for j, q in zip(JUNCTIONS, queues)]


def test_corridor_uses_the_busiest_junction_and_sends_to_all():
    d = make(scope="corridor")
    for i in range(3):
        *rest, last = corridor_window(30 * i, [LOW, LOW, HIGH, LOW])
        assert all(d.on_metrics(m, 0) == [] for m in rest)
        cmds = d.on_metrics(last, 0)
    assert [c["tls_id"] for c in cmds] == JUNCTIONS
    assert {c["new_plan"] for c in cmds} == {"high"}


def test_reason_names_the_junction_that_set_the_level():
    """J3's queue sets the level, while J1 has the highest occupancy (still below its threshold)."""
    d = make(scope="corridor")
    for i in range(3):
        group = corridor_window(30 * i, [LOW, LOW, HIGH, LOW])
        group[0]["avg_occupancy"] = 0.25
        cmds = [c for m in group for c in d.on_metrics(m, 0)]
    assert "(busiest J3)" in cmds[0]["reason"]


def test_corridor_forgets_a_window_that_never_completed():
    d = make(scope="corridor", consecutive_windows=1)
    d.on_metrics(window(0, HIGH, tls="J1"), 0)  # the rest of window 0 never arrives
    cmds = [c for m in corridor_window(30, [LOW] * 4) for c in d.on_metrics(m, 0)]
    assert {c["new_plan"] for c in cmds} == {"low"}
    assert d.pending == {}
    assert d.on_metrics(window(0, HIGH, tls="J2"), 0) == []  # late part of window 0


# ------------------------------------------------------------ config

def test_service_starts_with_the_project_config():
    import service
    decider, cfg = service.load_decider(service.find_root())
    assert decider.windows_needed == cfg["consecutive_windows"]


@pytest.mark.parametrize("changes", [
    {"scope": "city"},
    {"down_ratio": 1.5},
    {"medium_up": {"queue": 20, "occupancy": 0.3}},           # medium above high
    {"medium_up": {"queue": 8}},                                # different metrics
    {"medium_up": {"speed": 5, "occupancy": 0.3}, "high_up": {"speed": 9, "occupancy": 0.5}},
    {"plans": {"low": "low", "medium": "medium", "high": "turbo"}},
])
def test_bad_config_is_refused(changes):
    with pytest.raises(ValueError):
        make(**changes)
