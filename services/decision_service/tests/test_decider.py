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
CFG = {"metric": "avg_occupancy", "scope": "junction", "hysteresis": 0.03, "min_hold_s": 60,
       "levels": [{"plan": "low"}, {"plan": "medium", "from": 0.15}, {"plan": "high", "from": 0.30}]}


def window(start, occ, tls="J1", run="r1"):
    return {"run_id": run, "tls_id": tls, "window_start": float(start), "window_end": float(start + 30),
            "avg_queue": 0.0, "avg_wait": 0.0, "avg_speed": 0.0, "avg_occupancy": occ,
            "max_produced_at_ms": 1000 + start, "computed_at_ms": 0}


def plans(decider, values, **kw):
    """Feeds one window per value; returns the new plan per window (None = no command)."""
    out = []
    for i, v in enumerate(values):
        cmds = decider.on_metrics(window(30 * i, v, **kw), now_ms=5)
        assert len(cmds) <= 1
        out.append(cmds[0]["new_plan"] if cmds else None)
    return out


def make(**changes):
    return Decider({**CFG, **changes}, NET["plans"], NET["default_plan"], JUNCTIONS)


def test_first_window_leaves_the_default_plan():
    assert plans(make(), [0.05]) == ["low"]
    assert plans(make(), [0.20]) == ["medium"]
    assert plans(make(), [0.40]) == ["high"]


def test_command_matches_the_control_schema():
    (cmd,) = make().on_metrics(window(60, 0.4), now_ms=777)
    assert cmd == {"run_id": "r1", "tls_id": "J1", "new_plan": "high",
                   "reason": "avg_occupancy=0.400: fixed -> high",
                   "source_produced_at_ms": 1060, "decided_at_ms": 777}


def test_only_changes_are_sent():
    assert plans(make(), [0.2, 0.2, 0.22, 0.18]) == ["medium", None, None, None]


def test_hysteresis_keeps_the_level_near_the_threshold():
    # medium from 0.15: going down needs < 0.12
    assert plans(make(min_hold_s=0), [0.2, 0.13, 0.12, 0.11]) == ["medium", None, None, "low"]


def test_min_hold_delays_the_next_change():
    # change at window_end 30; next one allowed from window_end 90
    assert plans(make(min_hold_s=60), [0.4, 0.05, 0.05, 0.05]) == ["high", None, "low", None]


def test_big_jump_skips_a_level():
    assert plans(make(min_hold_s=0), [0.05, 0.5]) == ["low", "high"]


def test_junctions_and_runs_are_separate():
    d = make()
    assert d.on_metrics(window(0, 0.4, tls="J1"), 0)[0]["new_plan"] == "high"
    assert d.on_metrics(window(0, 0.4, tls="J2"), 0)[0]["new_plan"] == "high"
    assert d.on_metrics(window(0, 0.4, run="r2"), 0)[0]["new_plan"] == "high"


def test_old_or_repeated_windows_are_ignored():
    d = make(min_hold_s=0)
    assert d.on_metrics(window(60, 0.4), 0)[0]["new_plan"] == "high"
    assert d.on_metrics(window(30, 0.05), 0) == []
    assert d.on_metrics(window(60, 0.05), 0) == []


def test_service_starts_with_the_project_config():
    import service
    decider, cfg = service.load_decider(service.find_root())
    assert decider.scope == cfg["scope"]


@pytest.mark.parametrize("levels", [
    [{"plan": "low"}, {"plan": "turbo", "from": 0.2}],
    [{"plan": "low"}, {"plan": "high", "from": 0.3}, {"plan": "medium", "from": 0.1}],
    [{"plan": "low", "from": 0.1}],
])
def test_bad_config_is_refused(levels):
    with pytest.raises(ValueError):
        make(levels=levels)


def corridor_window(start, values, run="r1"):
    """One window of every junction; values in junction order."""
    return [window(start, v, tls=j, run=run) for j, v in zip(JUNCTIONS, values)]


def test_corridor_waits_for_all_junctions_and_uses_the_highest():
    d = make(scope="corridor")
    *first, last = corridor_window(0, [0.05, 0.05, 0.35, 0.05])
    for m in first:
        assert d.on_metrics(m, 0) == []
    cmds = d.on_metrics(last, 0)
    assert [c["tls_id"] for c in cmds] == JUNCTIONS
    assert {c["new_plan"] for c in cmds} == {"high"}
    assert "(J3)" in cmds[0]["reason"]
    assert cmds[0]["source_produced_at_ms"] == 1000


def test_corridor_forgets_a_window_that_never_completed():
    d = make(scope="corridor", min_hold_s=0)
    d.on_metrics(window(0, 0.4, tls="J1"), 0)  # the rest of window 0 never arrives
    cmds = [c for m in corridor_window(30, [0.05] * 4) for c in d.on_metrics(m, 0)]
    assert {c["new_plan"] for c in cmds} == {"low"}
    assert d.pending == {}
    assert d.on_metrics(window(0, 0.4, tls="J2"), 0) == []  # late part of window 0


def test_corridor_ignores_unknown_junctions():
    assert make(scope="corridor").on_metrics(window(0, 0.4, tls="J9"), 0) == []


def test_unknown_scope_is_refused():
    with pytest.raises(ValueError):
        make(scope="city")
