"""Turns 30 s window metrics into plan changes. No Kafka here, so it is easy to test.

Rules (config/thresholds.yaml):
  level      low / medium / high. A level is reached when any of its metrics is at or
             above its "up" threshold (e.g. queue >= 8 or occupancy >= 0.30).
  hysteresis going back down needs every metric below down_ratio x the up threshold.
  consecutive_windows
             that many windows in a row must call for a change in the same direction
             (all above or all below the current level); the plan then moves to the
             level closest to the current one among them. So medium, high, medium
             means "at least medium" and does not restart the count.
  min_control_interval_s
             at least this many simulated seconds since the last plan change.
A command is only sent when the plan really changes.
A run starts on the default plan (fixed). It has the cycle of the medium plan (90 s),
so the start counts as level medium: leaving it needs the same evidence as any change.

scope: junction  each junction decides on its own values.
scope: corridor  a window is decided once every junction has sent it, on the highest
                 value of each metric, i.e. the level of the busiest junction; every
                 junction gets the same plan, so the cycles stay equal and the lights of
                 the street stay in step (green wave).
"""

LEVELS = ["low", "medium", "high"]
# config name -> field of the traffic.metrics message
METRICS = {"queue": "avg_queue", "occupancy": "avg_occupancy", "wait": "avg_wait"}


class Decider:
    def __init__(self, cfg, plans, default_plan, junctions):
        self.up = [None, cfg["medium_up"], cfg["high_up"]]  # index = level
        for up in self.up[1:]:
            unknown = set(up) - set(METRICS)
            if unknown or not up:
                raise ValueError(f"thresholds may only use {list(METRICS)}, got {sorted(up)}")
        if set(self.up[1]) != set(self.up[2]):
            raise ValueError("medium_up and high_up must use the same metrics")
        for name in self.up[1]:
            if self.up[1][name] >= self.up[2][name]:
                raise ValueError(f"medium_up.{name} must be below high_up.{name}")
        self.down_ratio = cfg["down_ratio"]
        if not 0 < self.down_ratio <= 1:
            raise ValueError("down_ratio must be in (0, 1]")
        self.windows_needed = cfg["consecutive_windows"]
        self.min_interval = cfg["min_control_interval_s"]
        self.scope = cfg["scope"]
        if self.scope not in ("junction", "corridor"):
            raise ValueError(f"scope must be junction or corridor, not {self.scope!r}")
        self.plan_of = cfg["plans"]  # level -> plan
        if set(self.plan_of) != set(LEVELS) or not set(self.plan_of.values()) <= set(plans):
            raise ValueError(f"plans must map {LEVELS} to plans of config/network.yaml")
        self.default_plan = default_plan
        self.junctions = list(junctions)
        self.state = {}    # (run_id, junction or "corridor") -> dict, see decide()
        self.pending = {}  # corridor: (run_id, window_start) -> {tls_id: metrics}

    # ------------------------------------------------------------ levels

    def above(self, values, level, ratio=1.0):
        """True if any metric is at or above ratio x the up threshold of level."""
        return any(values[METRICS[name]] >= ratio * limit for name, limit in self.up[level].items())

    def level_for(self, values, current):
        """Level for one window, given the level now in force."""
        up = 2 if self.above(values, 2) else 1 if self.above(values, 1) else 0
        if up > current:
            return up
        down = 2 if self.above(values, 2, self.down_ratio) else 1 if self.above(values, 1, self.down_ratio) else 0
        return min(current, down)

    # ------------------------------------------------------------ windows

    def on_metrics(self, m, now_ms):
        """m: one traffic.metrics message. Returns a list of traffic.control messages."""
        if self.scope == "junction":
            return self.decide((m["run_id"], m["tls_id"]), [m], m, now_ms)

        if m["tls_id"] not in self.junctions:
            return []
        run = m["run_id"]
        st = self.state.get((run, "corridor"))
        if st and st["last_window"] is not None and m["window_start"] <= st["last_window"]:
            return []  # decided already
        window = self.pending.setdefault((run, m["window_start"]), {})
        window[m["tls_id"]] = m
        if len(window) < len(self.junctions):
            return []
        # complete: forget older windows of this run that never completed
        for key in [k for k in self.pending if k[0] == run and k[1] <= m["window_start"]]:
            del self.pending[key]
        group = [window[j] for j in self.junctions]
        busiest = {field: max(g[field] for g in group) for field in METRICS.values()}
        return self.decide((run, "corridor"), group, {**group[0], **busiest}, now_ms)

    def busiest(self, group):
        """Junction closest to (or furthest above) its thresholds, on any metric: the one that
        set the corridor's level, whether queue or occupancy triggered it."""
        up = self.up[1]
        return max(group, key=lambda g: max(g[METRICS[n]] / up[n] for n in up))

    def decide(self, key, group, values, now_ms):
        first = group[0]
        st = self.state.setdefault(key, {
            "level": LEVELS.index("medium"), "plan": self.default_plan, "changed_at": None,
            "last_window": None, "last_end": None, "candidate": None, "streak": 0})
        if st["last_window"] is not None and first["window_start"] <= st["last_window"]:
            return []  # old or repeated window
        if st["last_end"] is not None and first["window_start"] != st["last_end"]:
            st["candidate"], st["streak"] = None, 0  # a window is missing: start counting again
        st["last_window"], st["last_end"] = first["window_start"], first["window_end"]

        level = self.level_for(values, st["level"])
        if self.plan_of[LEVELS[level]] == st["plan"]:
            st["candidate"], st["streak"] = None, 0  # no change needed
            return []
        side = "up" if level >= st["level"] else "down"
        if st["candidate"] and st["candidate"][0] == side:
            closest = min if side == "up" else max
            st["candidate"] = (side, closest(st["candidate"][1], level))
            st["streak"] += 1
        else:
            st["candidate"], st["streak"] = (side, level), 1
        if st["streak"] < self.windows_needed:
            return []
        if st["changed_at"] is not None and first["window_end"] - st["changed_at"] < self.min_interval:
            return []  # keep the streak; change as soon as the interval is over

        level = st["candidate"][1]
        old_plan, plan = st["plan"], self.plan_of[LEVELS[level]]
        st.update(level=level, plan=plan, changed_at=first["window_end"], candidate=None, streak=0)
        shown = ", ".join(f"{n}={values[METRICS[n]]:.2f}" for n in self.up[1])
        where = f" (busiest {self.busiest(group)['tls_id']})" if len(group) > 1 else ""
        reason = f"{LEVELS[level].upper()} x{self.windows_needed}: {shown}{where}: {old_plan} -> {plan}"
        return [{"run_id": g["run_id"], "tls_id": g["tls_id"], "new_plan": plan, "reason": reason,
                 "source_produced_at_ms": int(max(x["max_produced_at_ms"] for x in group)),
                 "decided_at_ms": now_ms} for g in group]
