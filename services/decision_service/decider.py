"""Turns 30 s window metrics into plan changes. No Kafka here, so it is easy to test.

The density level comes from one metric (config/decision.yaml, e.g. avg_occupancy).
Each level has a plan. To avoid flip-flopping:
  - going up needs value >= the level's threshold,
    going down needs value < threshold - hysteresis;
  - after a change the plan is kept for at least min_hold_s simulated seconds.
A command is only sent when a junction's plan really changes.

scope: junction  each junction gets its own plan from its own value.
scope: corridor  the window is decided once all junctions have sent it; the value is
                 the highest of the junctions and every junction gets the same plan.
                 Equal cycles keep the lights of the street in step (green wave).
"""


class Decider:
    def __init__(self, decision_cfg, plans, default_plan, junctions):
        self.metric = decision_cfg["metric"]
        self.hysteresis = decision_cfg["hysteresis"]
        self.min_hold_s = decision_cfg["min_hold_s"]
        self.scope = decision_cfg["scope"]
        if self.scope not in ("junction", "corridor"):
            raise ValueError(f"scope must be junction or corridor, not {self.scope!r}")
        # [(plan, lower bound)], ascending; the first level starts at -inf
        self.levels = [(lvl["plan"], lvl.get("from", float("-inf"))) for lvl in decision_cfg["levels"]]
        bounds = [b for _, b in self.levels]
        if bounds != sorted(bounds) or bounds[0] != float("-inf"):
            raise ValueError("levels must be ascending and only the first may have no 'from'")
        for plan, _ in self.levels:
            if plan not in plans:
                raise ValueError(f"unknown plan in config/decision.yaml: {plan}")
        self.plans = [p for p, _ in self.levels]
        self.default_plan = default_plan
        self.junctions = list(junctions)
        self.state = {}    # (run_id, group) -> {"plan", "changed_at", "last_window"}
        self.pending = {}  # corridor: (run_id, window_start) -> {tls_id: metrics}

    def level_for(self, value, current):
        """Index of the level for value, starting from the current level (hysteresis)."""
        i = current
        while i + 1 < len(self.levels) and value >= self.levels[i + 1][1]:
            i += 1
        while i > 0 and value < self.levels[i][1] - self.hysteresis:
            i -= 1
        return i

    def on_metrics(self, m, now_ms):
        """m: one traffic.metrics message. Returns a list of traffic.control messages."""
        if self.scope == "junction":
            return self.decide((m["run_id"], m["tls_id"]), [m], now_ms)

        if m["tls_id"] not in self.junctions:
            return []
        run = m["run_id"]
        st = self.state.get((run, "corridor"))
        if st and st["last_window"] is not None and m["window_start"] <= st["last_window"]:
            return []  # this window was decided already
        window = self.pending.setdefault((run, m["window_start"]), {})
        window[m["tls_id"]] = m
        if len(window) < len(self.junctions):
            return []
        # complete: decide it and forget older windows of the run that never completed
        for key in [k for k in self.pending if k[0] == run and k[1] <= m["window_start"]]:
            del self.pending[key]
        return self.decide((run, "corridor"), [window[j] for j in self.junctions], now_ms)

    def decide(self, key, group, now_ms):
        first = group[0]
        st = self.state.setdefault(key, {"plan": self.default_plan, "changed_at": None, "last_window": None})
        if st["last_window"] is not None and first["window_start"] <= st["last_window"]:
            return []  # old or repeated window
        st["last_window"] = first["window_start"]

        top = max(group, key=lambda m: m[self.metric])
        value = top[self.metric]
        current = self.plans.index(st["plan"]) if st["plan"] in self.plans else 0
        target = self.plans[self.level_for(value, current)]
        if target == st["plan"]:
            return []
        if st["changed_at"] is not None and first["window_end"] - st["changed_at"] < self.min_hold_s:
            return []

        where = f" ({top['tls_id']})" if len(group) > 1 else ""
        reason = f"{self.metric}={value:.3f}{where}: {st['plan']} -> {target}"
        st["plan"], st["changed_at"] = target, first["window_end"]
        return [{"run_id": m["run_id"], "tls_id": m["tls_id"], "new_plan": target, "reason": reason,
                 "source_produced_at_ms": int(max(g["max_produced_at_ms"] for g in group)),
                 "decided_at_ms": now_ms} for m in group]
