"""SUMO without Kafka: run from the repo root with  python -m pytest services/sumo_runner"""
import sys
from pathlib import Path

import pytest
import traci
import yaml

sys.path.insert(0, str(Path(__file__).parents[1]))
import runner  # noqa: E402

CFG = yaml.safe_load((runner.ROOT / "config" / "network.yaml").read_text(encoding="utf-8"))
TOPICS = {"raw": "raw", "control": "control", "events": "events"}
# Columns of raw_queue in clickhouse/init/01_schema.sql
RAW_FIELDS = {"run_id": str, "tls_id": str, "sim_time": float, "event_ts_ms": int, "queue_len": int,
              "waiting_time": float, "mean_speed": float, "occupancy": float, "vehicle_count": int,
              "active_plan": str, "produced_at_ms": int}


def run(mode, commands=(), end=300, scenario="normal", run_id="test"):
    """Runs a short simulation; each command is sent once sim_time reaches its 'at'."""
    sent, waiting = [], sorted(commands, key=lambda c: c["at"])

    def poll():
        out = []
        while waiting and traci.simulation.getTime() >= waiting[0]["at"]:
            out.append({k: v for k, v in waiting.pop(0).items() if k != "at"})
        return out

    r = runner.Runner(CFG, scenario, mode, 1, 0, run_id, lambda t, k, m: sent.append((t, k, m)), poll,
                      TOPICS, end=end, log=lambda *_: None)
    summary = r.run()
    raw = [m for t, _, m in sent if t == "raw"]
    events = [m for t, _, m in sent if t == "events"]
    return summary, raw, events


def test_raw_messages_match_the_clickhouse_schema():
    summary, raw, _ = run("fixed", end=120)
    assert summary["raw_sent"] == len(raw) == 120 * len(CFG["junctions"])
    for msg in raw:
        assert set(msg) == set(RAW_FIELDS)
        for field, kind in RAW_FIELDS.items():
            assert isinstance(msg[field], kind), field
        assert 0 <= msg["occupancy"] <= 1
        assert msg["queue_len"] <= msg["vehicle_count"]
        assert msg["active_plan"] == "fixed"
    assert {m["tls_id"] for m in raw} == set(CFG["junctions"])
    assert max(m["vehicle_count"] for m in raw) > 0
    assert (runner.ROOT / "results" / "test" / "tripinfo.xml").exists()


def test_command_is_applied_at_the_next_phase_start():
    cmd = {"at": 50, "run_id": "test", "tls_id": "J2", "new_plan": "high", "reason": "t",
           "source_produced_at_ms": 123, "decided_at_ms": 124}
    summary, raw, events = run("adaptive", [cmd], end=400)
    assert summary["commands_applied"] == 1
    (event,) = events
    assert event["tls_id"] == "J2" and event["applied_plan"] == "high"
    assert event["source_produced_at_ms"] == 123
    # waits at most for the longest phase of the fixed plan
    assert 50 <= event["sim_time"] <= 50 + CFG["plans"]["fixed"]["main_green"]
    j2 = [m for m in raw if m["tls_id"] == "J2"]
    assert all(m["active_plan"] == "fixed" for m in j2 if m["sim_time"] < event["sim_time"])
    assert all(m["active_plan"] == "high" for m in j2 if m["sim_time"] >= event["sim_time"])
    assert all(m["active_plan"] == "fixed" for m in raw if m["tls_id"] != "J2")


def test_phases_keep_the_new_plans_length_after_a_change():
    """The phase in which a command is applied lasts as long as in the new plan, not one step more."""
    cmd = {"at": 50, "run_id": "test", "tls_id": "J2", "new_plan": "high"}
    lengths = []  # [phase index, steps shown] for J2 once it runs the high plan
    original = runner.Junction.step

    def step(self):
        applied = original(self)
        if self.tls_id == "J2" and self.plan == "high":
            phase = traci.trafficlight.getPhase(self.sumo_tls)
            if not lengths or lengths[-1][0] != phase:
                lengths.append([phase, 0])
            lengths[-1][1] += 1
        return applied

    runner.Junction.step = step
    try:
        run("adaptive", [cmd], end=400)
    finally:
        runner.Junction.step = original
    high = CFG["plans"]["high"]
    expected = [high["main_green"], CFG["yellow_s"], CFG["all_red_s"], high["side_green"],
                CFG["yellow_s"], CFG["all_red_s"]]
    for phase, steps in lengths[:-1]:  # the last phase is cut by the end of the run
        assert steps == expected[phase], (phase, steps)


@pytest.mark.parametrize("bad", [
    {"run_id": "other_run", "tls_id": "J1", "new_plan": "high"},
    {"run_id": "test", "tls_id": "J9", "new_plan": "high"},
    {"run_id": "test", "tls_id": "J1", "new_plan": "turbo"},
])
def test_wrong_commands_change_nothing(bad):
    _, raw, events = run("adaptive", [{"at": 10, **bad}], end=150)
    assert events == []
    assert {m["active_plan"] for m in raw} == {"fixed"}


def test_fixed_mode_ignores_commands():
    cmd = {"at": 10, "run_id": "test", "tls_id": "J1", "new_plan": "high", "source_produced_at_ms": 1}
    summary, raw, events = run("low", [cmd], end=150)
    assert events == [] and summary["commands_ignored"] == 1
    assert {m["active_plan"] for m in raw} == {"low"}


def test_unknown_mode_is_refused():
    with pytest.raises(SystemExit):
        runner.Runner(CFG, "normal", "turbo", 1, 0, "test", None, None, TOPICS)


def test_a_finished_run_id_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    (tmp_path / "results" / "done_run").mkdir(parents=True)
    (tmp_path / "results" / "done_run" / "run.json").write_text("{}")
    with pytest.raises(SystemExit, match="already holds a finished run"):
        runner.check_run("done_run", 10, "10")
    runner.check_run("new_run", 10, "10")  # a new run_id is fine


@pytest.mark.parametrize("sim_speed, env_speed", [(0, "10"), (0, None), (20, "10")])
def test_sim_speed_must_match_spark(tmp_path, monkeypatch, sim_speed, env_speed):
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    with pytest.raises(SystemExit, match="SIM_SPEED"):
        runner.check_run("new_run", sim_speed, env_speed)


def test_gui_keeps_the_scenarios_own_additional_files():
    # -a replaces the .sumocfg's list; without this lane_closure would run without its closure
    files = [Path(f).name for f in runner.scenario_additionals(
        runner.ROOT / "sumo" / "scenarios" / "lane_closure" / "lane_closure.sumocfg")]
    assert files == ["tls_programs.add.xml", "detectors.add.xml", "lane_closure.add.xml"]
    assert all(Path(f).exists() for f in runner.scenario_additionals(
        runner.ROOT / "sumo" / "scenarios" / "surge" / "surge.sumocfg"))
