"""sumo_runner: runs one SUMO scenario, sends measurements to Kafka and applies plan changes.

Every simulated second, one traffic.raw message per junction (J1..J4).
In MODE=adaptive it reads traffic.control and switches the junction's signal plan;
each applied change is reported on traffic.events.

Settings come from .env (SCENARIO, MODE, SEED, SIM_SPEED, RUN_ID, KAFKA_BOOTSTRAP, TOPIC_*).
Command-line options override them, e.g. on your own computer:

    python services/sumo_runner/runner.py --bootstrap localhost:29092 --scenario surge --mode adaptive --gui

MODE is "adaptive" or the name of a plan in config/network.yaml (fixed, low, medium, high):
then the whole run uses that plan and commands are ignored.
"""
import argparse
import json
import os
import shutil
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import traci
import yaml


def find_root():
    """Project root: the folder that holds config/network.yaml (repo root, or /app in Docker)."""
    for folder in Path(__file__).resolve().parents:
        if (folder / "config" / "network.yaml").exists():
            return folder
    raise SystemExit("config/network.yaml not found")


ROOT = find_root()


def now_ms():
    return int(time.time() * 1000)


# ---------------------------------------------------------------- measurements

def junction_lanes(sumo_tls, prefix):
    """Detector IDs of the lanes entering the junction, in a fixed order."""
    lanes = sorted(set(traci.trafficlight.getControlledLanes(sumo_tls)))
    return [prefix + lane for lane in lanes], lanes


def measure(detectors, lanes):
    """One traffic.raw measurement of a junction from its E2 detectors.

    queue_len      vehicles standing in a jam on the detectors
    waiting_time   sum of the waiting seconds of those vehicles (s)
    mean_speed     mean speed of the vehicles on the detectors (m/s); speed limit if none
    occupancy      share of detector length covered by vehicles, mean of the lanes (0..1)
    vehicle_count  vehicles on the detectors
    """
    queue = count = 0
    wait = speed_sum = occ = 0.0
    for det in detectors:
        n = traci.lanearea.getLastStepVehicleNumber(det)
        count += n
        queue += traci.lanearea.getJamLengthVehicle(det)
        occ += traci.lanearea.getLastStepOccupancy(det) / 100
        if n:
            speed_sum += traci.lanearea.getLastStepMeanSpeed(det) * n
            wait += sum(traci.vehicle.getWaitingTime(v) for v in traci.lanearea.getLastStepVehicleIDs(det))
    if count:
        mean_speed = speed_sum / count
    else:  # empty road: free flow
        mean_speed = sum(traci.lane.getMaxSpeed(lane) for lane in lanes) / len(lanes)
    return {"queue_len": int(queue), "waiting_time": round(wait, 1), "mean_speed": round(mean_speed, 2),
            "occupancy": round(occ / len(detectors), 4), "vehicle_count": int(count)}


# ---------------------------------------------------------------- plan changes

class Junction:
    """A traffic light and the plan change waiting for it.

    All plans have the same six phases (main green, yellow, all red, side green, yellow,
    all red), only the green times differ. A command is applied when the next phase starts:
    the program is swapped and that phase gets its full length from the new plan, so no
    phase is cut short and no light jumps.
    """

    def __init__(self, tls_id, sumo_tls, plan):
        self.tls_id, self.sumo_tls, self.plan = tls_id, sumo_tls, plan
        self.pending = None  # control message waiting for the next phase start
        self.phase = None

    def set_plan(self, plan):
        traci.trafficlight.setProgram(self.sumo_tls, plan)
        self.plan = plan

    def step(self):
        """Call after each simulation step; returns the applied command or None."""
        phase = traci.trafficlight.getPhase(self.sumo_tls)
        started = phase != self.phase
        self.phase = phase
        if not (started and self.pending):
            return None
        cmd, self.pending = self.pending, None
        self.set_plan(cmd["new_plan"])
        # Restart this phase with the new plan's length. It has already been shown for one step,
        # so that step is taken off, otherwise the phase would last one step longer.
        traci.trafficlight.setPhase(self.sumo_tls, phase)
        length = traci.trafficlight.getPhaseDuration(self.sumo_tls)
        traci.trafficlight.setPhaseDuration(self.sumo_tls, length - traci.simulation.getDeltaT())
        return cmd


# ---------------------------------------------------------------- run

# Drawn on top of the scenario in sumo-gui only (see sumo/gui); the same files as sumo/gui/izle.sh
GUI_EXTRAS = ["gui/background.add.xml", "gui/labels.add.xml"]


def scenario_additionals(sumocfg):
    """The additional files a .sumocfg loads, as paths. -a on the command line replaces them,
    so they are passed again with the GUI extras (lane_closure's closure is one of them)."""
    value = ET.parse(sumocfg).find("input/additional-files").get("value")
    return [str((Path(sumocfg).parent / f.strip()).resolve()) for f in value.split(",") if f.strip()]


def sumo_binary(name):
    """sumo / sumo-gui of the eclipse-sumo package (requirements.txt), else from PATH.
    The package comes first: a separately installed sumo-gui may not draw on macOS."""
    try:
        import sumo
    except ImportError:
        return shutil.which(name) or name
    return str(Path(sumo.SUMO_HOME) / "bin" / name)


class Runner:
    """Runs one scenario. publish(topic, key, message) and poll() -> [message] hide Kafka,
    so tests can run it without a broker."""

    def __init__(self, cfg, scenario, mode, seed, sim_speed, run_id, publish, poll, topics,
                 gui=False, end=None, log=print):
        self.cfg, self.mode, self.run_id = cfg, mode, run_id
        self.publish, self.poll, self.topics, self.log = publish, poll, topics, log
        self.sim_speed = sim_speed
        if mode != "adaptive" and mode not in cfg["plans"]:
            raise SystemExit(f"MODE must be adaptive or one of {list(cfg['plans'])}, not {mode!r}")

        sumocfg = ROOT / "sumo" / "scenarios" / scenario / f"{scenario}.sumocfg"
        if not sumocfg.exists():
            raise SystemExit(f"scenario not found: {sumocfg}")
        self.out_dir = ROOT / "results" / run_id
        self.out_dir.mkdir(parents=True, exist_ok=True)
        cmd = [sumo_binary("sumo-gui" if gui else "sumo"), "-c", str(sumocfg), "--seed", str(seed),
               "--tripinfo-output", str(self.out_dir / "tripinfo.xml"),
               "--no-step-log", "--no-warnings"]
        if end is not None:
            cmd += ["--end", str(end)]
        if gui:
            # Buildings, junction names and the running plan, only on screen (see sumo/gui)
            shown = ",".join(scenario_additionals(sumocfg) + [str(ROOT / "sumo" / f) for f in GUI_EXTRAS])
            cmd += ["--start", "--quit-on-end", "-a", shown,
                    "--gui-settings-file", str(ROOT / "sumo" / "gui" / "sunum.view.xml")]
        traci.start(cmd)
        self.end = traci.simulation.getEndTime()

        plan = cfg["default_plan"] if mode == "adaptive" else mode
        prefix = cfg["detectors"]["id_prefix"]
        self.junctions, self.detectors = {}, {}
        for tls_id, j in cfg["junctions"].items():
            junction = Junction(tls_id, j["sumo_tls"], plan)
            junction.set_plan(plan)
            self.junctions[tls_id] = junction
            self.detectors[tls_id] = junction_lanes(j["sumo_tls"], prefix)
        self.stats = {"raw_sent": 0, "commands_received": 0, "commands_applied": 0, "commands_ignored": 0}

    def take_commands(self):
        for msg in self.poll():
            if msg.get("run_id") != self.run_id:
                continue  # another run's command
            self.stats["commands_received"] += 1
            junction = self.junctions.get(msg.get("tls_id"))
            plan = msg.get("new_plan")
            if self.mode != "adaptive" or junction is None or plan not in self.cfg["plans"]:
                self.stats["commands_ignored"] += 1
                self.log(f"ignored command: {msg}")
                continue
            junction.pending = msg  # a newer command replaces one that has not been applied yet

    def run(self):
        try:
            return self._run()
        finally:
            if traci.isLoaded():
                traci.close()  # SUMO writes tripinfo.xml now; also after an error

    def _run(self):
        start_ms = now_ms()
        start_clock = time.monotonic()
        while traci.simulation.getTime() < self.end:
            self.take_commands()
            traci.simulationStep()
            sim_time = traci.simulation.getTime()

            for tls_id, junction in self.junctions.items():
                cmd = junction.step()
                if cmd:
                    self.stats["commands_applied"] += 1
                    self.publish(self.topics["events"], tls_id, {
                        "run_id": self.run_id, "tls_id": tls_id, "applied_plan": cmd["new_plan"],
                        "sim_time": sim_time, "source_produced_at_ms": int(cmd.get("source_produced_at_ms", 0)),
                        "applied_at_ms": now_ms()})
                msg = {"run_id": self.run_id, "tls_id": tls_id, "sim_time": sim_time,
                       "event_ts_ms": start_ms + int(sim_time * 1000)}
                msg.update(measure(*self.detectors[tls_id]))
                msg["active_plan"] = junction.plan
                msg["produced_at_ms"] = now_ms()
                self.publish(self.topics["raw"], tls_id, msg)
                self.stats["raw_sent"] += 1

            if sim_time % 300 == 0:
                self.log(f"sim_time {sim_time:.0f}/{self.end:.0f}  " +
                         "  ".join(f"{t}:{j.plan}" for t, j in self.junctions.items()))
            if self.sim_speed > 0:  # keep SIM_SPEED simulated seconds per real second
                delay = start_clock + sim_time / self.sim_speed - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
        traci.close()  # SUMO writes tripinfo.xml now

        summary = {"run_id": self.run_id, "mode": self.mode, "sim_end": self.end,
                   "real_seconds": round(time.monotonic() - start_clock, 1), **self.stats}
        (self.out_dir / "run.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        self.log(f"done: {summary}")
        return summary


# ---------------------------------------------------------------- Kafka

def kafka_io(bootstrap, run_id, control_topic, listen):
    """publish() and poll() backed by Kafka. Waits until the control topic is assigned,
    so no command sent after the start is missed."""
    from confluent_kafka import Consumer, Producer

    errors = []
    producer = Producer({"bootstrap.servers": bootstrap, "linger.ms": 20})

    def on_delivery(err, _msg):
        if err:
            errors.append(err)

    def publish(topic, key, msg):
        while True:
            try:
                producer.produce(topic, key=key, value=json.dumps(msg), on_delivery=on_delivery)
                break
            except BufferError:  # local queue full: let it drain
                producer.poll(0.1)
        producer.poll(0)
        if errors:
            raise SystemExit(f"Kafka delivery failed: {errors[0]}")

    if not listen:
        return publish, lambda: [], producer, None

    # A new group for every start: with offset "latest" only commands sent after this start are
    # read. A fixed group per run_id would continue from the offset an earlier attempt of the same
    # run left behind and could apply that attempt's commands.
    assigned = []
    consumer = Consumer({"bootstrap.servers": bootstrap,
                         "group.id": f"sumo_runner_{run_id}_{uuid.uuid4().hex[:8]}",
                         "auto.offset.reset": "latest", "enable.auto.commit": False})
    consumer.subscribe([control_topic], on_assign=lambda c, parts: assigned.extend(parts))
    deadline = time.monotonic() + 30
    while not assigned:
        consumer.poll(0.5)
        if time.monotonic() > deadline:
            raise SystemExit(f"no partition of {control_topic} assigned within 30 s")

    def poll():
        out = []
        for m in consumer.consume(num_messages=100, timeout=0):
            if m.error():
                continue
            try:
                out.append(json.loads(m.value()))
            except (ValueError, TypeError):
                print(f"skipped broken command: {m.value()!r}")
        return out

    return publish, poll, producer, consumer


def check_run(run_id, sim_speed, spark_sim_speed):
    """Refuses a run that would mix its data with another one in Kafka, Spark or ClickHouse."""
    if (ROOT / "results" / run_id / "run.json").exists():
        raise SystemExit(
            f"results/{run_id}/ already holds a finished run. Use another RUN_ID, or delete the "
            f"folder and the run's rows in ClickHouse (experiments/run_all.sh does both).")
    if sim_speed <= 0:
        raise SystemExit("SIM_SPEED must be above 0 with Kafka: Spark turns sim_time into event time "
                         "with it. 0 (as fast as possible) is only for runs without Kafka, e.g. tests.")
    if spark_sim_speed is not None and float(spark_sim_speed) != sim_speed:
        raise SystemExit(f"--sim-speed {sim_speed} differs from SIM_SPEED={spark_sim_speed} in .env, "
                         f"which Spark uses; Spark would drop the data as late. Change .env instead "
                         f"and recreate the containers.")


def main():
    env = os.environ.get
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--scenario", default=env("SCENARIO"))
    p.add_argument("--mode", default=env("MODE"))
    p.add_argument("--seed", type=int, default=env("SEED"))
    p.add_argument("--sim-speed", type=float, default=env("SIM_SPEED"),
                   help="simulated seconds per real second; 0 = as fast as possible")
    p.add_argument("--run-id", default=env("RUN_ID"), help="default: <scenario>_<mode>_s<seed>")
    p.add_argument("--bootstrap", default=env("KAFKA_BOOTSTRAP"))
    p.add_argument("--end", type=float, help="stop earlier than the scenario (simulated s)")
    p.add_argument("--gui", action="store_true", help="watch it in sumo-gui")
    a = p.parse_args()
    for name in ("scenario", "mode", "seed", "sim_speed", "bootstrap"):
        if getattr(a, name) is None:
            raise SystemExit(f"--{name.replace('_', '-')} or its .env value is missing")
    run_id = a.run_id or f"{a.scenario}_{a.mode}_s{a.seed}"
    check_run(run_id, a.sim_speed, env("SIM_SPEED"))
    topics = {"raw": env("TOPIC_RAW", "traffic.raw"), "control": env("TOPIC_CONTROL", "traffic.control"),
              "events": env("TOPIC_EVENTS", "traffic.events")}

    cfg = yaml.safe_load((ROOT / "config" / "network.yaml").read_text(encoding="utf-8"))
    publish, poll, producer, consumer = kafka_io(a.bootstrap, run_id, topics["control"], a.mode == "adaptive")
    print(f"run {run_id}: scenario={a.scenario} mode={a.mode} seed={a.seed} sim_speed={a.sim_speed}")
    try:
        Runner(cfg, a.scenario, a.mode, a.seed, a.sim_speed, run_id, publish, poll, topics,
               gui=a.gui, end=a.end).run()
    finally:
        left = producer.flush(30)
        if consumer is not None:
            consumer.close()
        if left:
            raise SystemExit(f"{left} messages were not delivered")


if __name__ == "__main__":
    main()
