"""I5: results of the 18 experiment runs (3 scenarios x 2 modes x 3 seeds).

Reads every results/<run_id>/tripinfo.xml whose run_id is <scenario>_<mode>_s<seed>
(mode fixed or adaptive), adds the measurements stored in ClickHouse and Spark's
progress file, and writes:

    results/runs.csv          one row per run
    results/continuity.csv    largest gap between two messages, per run and junction
    results/summary.csv       per scenario and metric: mean and std of the seeds, improvement %
    results/tables.md         the summary as Markdown tables, for the report
    results/figures/*.png     bar charts of the means with +-std error bars

Run from the repo root, with Docker (Kafka, ClickHouse) running:

    .venv/bin/python experiments/analyze.py
    .venv/bin/python experiments/analyze.py --no-clickhouse     # tripinfo only

Definitions (warm-up = the first WARMUP_S simulated seconds, left out of the traffic metrics):
  vehicles that depart during the warm-up are left out of the trip metrics;
  duration, speed     completed trips only (an unfinished trip has no real duration)
  waiting, stops      all vehicles, unfinished ones too, so the worst queues still count
  depart delay        time a vehicle waited to enter the network (not in waitingTime)
  throughput          vehicles that arrived between the end of the warm-up and the end of the run
  avg queue           mean of Spark's 30 s windows (all junctions) that start after the warm-up
  latency             every applied command: applied_at_ms - source_produced_at_ms
  improvement %       (fixed - adaptive) / fixed x 100 where lower is better,
                      (adaptive - fixed) / fixed x 100 where higher is better,
                      so a positive value always means adaptive did better.
"""
import argparse
import json
import math
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
WARMUP_S = 300
RUN_ID = re.compile(r"^(?P<scenario>[a-z_]+)_(?P<mode>fixed|adaptive)_s(?P<seed>\d+)$")
SCENARIOS = ["normal", "surge", "lane_closure"]  # order in tables and figures
MODES = ["fixed", "adaptive"]

# column -> (label in tables and figures, unit, higher is better)
METRICS = {
    "mean_waiting_s": ("Bekleme süresi (araç başına)", "sn", False),
    "mean_duration_s": ("Seyahat süresi", "sn", False),
    "mean_stops": ("Duruş sayısı (araç başına)", "", False),
    "mean_speed_ms": ("Ortalama hız", "m/sn", True),
    "throughput": ("Throughput (tamamlanan araç)", "araç", True),
    "mean_depart_delay_s": ("Ağa giriş gecikmesi", "sn", False),
    "unfinished": ("Bitmeyen yolculuk", "araç", False),
    "avg_queue": ("Ortalama kuyruk", "araç", False),
    "latency_p50_ms": ("Gecikme, medyan", "ms", False),
    "latency_p95_ms": ("Gecikme, 95. yüzdelik", "ms", False),
    "processed_rows_per_s": ("Spark işlenen kayıt/sn", "kayıt/sn", True),
    "max_gap_ms": ("En büyük mesaj boşluğu", "ms", False),
}
# Charts for the report: traffic metrics where fixed and adaptive are both defined
FIGURES = ["mean_waiting_s", "mean_duration_s", "mean_stops", "mean_speed_ms", "throughput", "avg_queue"]

FIXED_COLOR, ADAPTIVE_COLOR = "#257de0", "#f47230"
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"


# ---------------------------------------------------------------- tripinfo

def trip_metrics(path, warmup=WARMUP_S):
    """Traffic metrics of one run from SUMO's tripinfo.xml (see the module docstring)."""
    waiting, stops, delay, duration, speed = [], [], [], [], []
    throughput = unfinished = 0
    for _, el in ET.iterparse(path):
        if el.tag != "tripinfo":
            continue
        a = el.attrib
        depart, arrival = float(a["depart"]), float(a["arrival"])
        if arrival >= warmup:
            throughput += 1
        if depart >= warmup:
            waiting.append(float(a["waitingTime"]))
            stops.append(int(a["waitingCount"]))
            delay.append(float(a["departDelay"]))
            if arrival < 0:  # still driving when the run ended
                unfinished += 1
            else:
                d = float(a["duration"])
                duration.append(d)
                if d > 0:
                    speed.append(float(a["routeLength"]) / d)
        el.clear()
    mean = lambda xs: sum(xs) / len(xs) if xs else math.nan  # noqa: E731
    return {"vehicles": len(waiting), "throughput": throughput, "unfinished": unfinished,
            "mean_waiting_s": mean(waiting), "mean_stops": mean(stops), "mean_depart_delay_s": mean(delay),
            "mean_duration_s": mean(duration), "mean_speed_ms": mean(speed)}


def find_runs(results):
    """{run_id: (scenario, mode, seed)} for every results/<run_id>/tripinfo.xml with a valid name."""
    runs = {}
    for trip in sorted(Path(results).glob("*/tripinfo.xml")):
        m = RUN_ID.match(trip.parent.name)
        if m:
            runs[trip.parent.name] = (m["scenario"], m["mode"], int(m["seed"]))
        else:
            print(f"skipped {trip.parent.name}: not <scenario>_<fixed|adaptive>_s<seed>")
    return runs


# ---------------------------------------------------------------- ClickHouse

def clickhouse_query():
    """query(sql) -> DataFrame against the project's ClickHouse (settings from .env)."""
    import clickhouse_connect
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    client = clickhouse_connect.get_client(
        host=os.environ.get("CLICKHOUSE_HOST", "localhost"), port=int(os.environ["CLICKHOUSE_HTTP_PORT"]),
        username=os.environ["CLICKHOUSE_USER"], password=os.environ["CLICKHOUSE_PASSWORD"],
        database=os.environ["CLICKHOUSE_DB"])
    return client.query_df


def run_list(run_ids):
    """SQL list of run ids; the names were checked against RUN_ID, so they hold no quotes."""
    assert all(RUN_ID.match(r) for r in run_ids)
    return "(" + ", ".join(f"'{r}'" for r in run_ids) + ")"


def clickhouse_metrics(query, run_ids, warmup=WARMUP_S):
    """Per run: avg queue, latency, time span; per run and junction: message gaps."""
    runs = run_list(run_ids)
    queue = query(f"""
        SELECT run_id, avg(avg_queue) AS avg_queue
        FROM metrics WHERE run_id IN {runs} AND window_start >= {warmup}
        GROUP BY run_id""")
    latency = query(f"""
        SELECT run_id, count() AS commands_applied,
               quantileExact(0.5)(latency_ms) AS latency_p50_ms,
               quantileExact(0.95)(latency_ms) AS latency_p95_ms,
               max(latency_ms) AS latency_max_ms
        FROM latency WHERE run_id IN {runs}
        GROUP BY run_id""")
    span = query(f"""
        SELECT run_id, min(produced_at_ms) AS first_ms, max(produced_at_ms) AS last_ms
        FROM raw WHERE run_id IN {runs}
        GROUP BY run_id""")
    # Messages of a junction in simulation order; gap = time between two neighbours (none for the first).
    # duplicates > 0 means the same run_id was run twice: its numbers are not usable.
    gaps = query(f"""
        SELECT run_id, tls_id, count() AS messages, count() - uniqExact(sim_time) AS duplicates,
               max(if(n > 1, gap_ms, NULL)) AS max_gap_ms, max(if(n > 1, sim_gap, NULL)) AS max_sim_gap_s
        FROM
        (
            SELECT run_id, tls_id, sim_time,
                   produced_at_ms - lagInFrame(produced_at_ms) OVER w AS gap_ms,
                   sim_time - lagInFrame(sim_time) OVER w AS sim_gap,
                   row_number() OVER w AS n
            FROM raw WHERE run_id IN {runs}
            WINDOW w AS (PARTITION BY run_id, tls_id ORDER BY sim_time ROWS BETWEEN 1 PRECEDING AND CURRENT ROW)
        )
        GROUP BY run_id, tls_id
        ORDER BY run_id, tls_id""")
    # An empty result (e.g. no latency in fixed-only runs) may come back without columns
    by_run = lambda df: df.set_index("run_id") if "run_id" in df else pd.DataFrame(index=pd.Index([], name="run_id"))  # noqa: E731
    per_run = (gaps.groupby("run_id").agg(max_gap_ms=("max_gap_ms", "max"), duplicates=("duplicates", "sum"))
               if "run_id" in gaps else by_run(gaps))
    out = pd.DataFrame(index=pd.Index(run_ids, name="run_id"))
    for part in (by_run(span), by_run(queue), by_run(latency), per_run):
        out = out.join(part, how="left")
    return out, gaps


def spark_rate(progress_file, spans):
    """Mean processedRowsPerSecond of the progress lines logged while each run was sending."""
    if not Path(progress_file).exists():
        print(f"no Spark progress file at {progress_file}")
        return pd.Series(dtype=float, name="processed_rows_per_s")
    lines = [json.loads(line) for line in Path(progress_file).read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        return pd.Series(dtype=float, name="processed_rows_per_s")
    progress = pd.DataFrame(lines)
    rates = {}
    for run_id, row in spans.iterrows():
        during = progress[(progress["logged_at_ms"] >= row["first_ms"]) & (progress["logged_at_ms"] <= row["last_ms"])]
        rates[run_id] = during["processedRowsPerSecond"].mean() if len(during) else math.nan
    return pd.Series(rates, name="processed_rows_per_s")


# ---------------------------------------------------------------- summary

def summarize(runs):
    """Long table: scenario, metric, mean/std/n per mode, improvement %."""
    rows = []
    for scenario in [s for s in SCENARIOS if s in set(runs["scenario"])]:
        for metric, (label, unit, higher_better) in METRICS.items():
            if metric not in runs:
                continue
            row = {"scenario": scenario, "metric": metric, "label": label, "unit": unit}
            for mode in MODES:
                values = runs[(runs["scenario"] == scenario) & (runs["mode"] == mode)][metric].dropna()
                row[f"{mode}_mean"] = values.mean() if len(values) else math.nan
                row[f"{mode}_std"] = values.std(ddof=1) if len(values) > 1 else math.nan
                row[f"{mode}_n"] = len(values)
            f, a = row["fixed_mean"], row["adaptive_mean"]
            if pd.notna(f) and pd.notna(a) and f != 0:
                row["improvement_pct"] = ((a - f) if higher_better else (f - a)) / f * 100
            else:
                row["improvement_pct"] = math.nan
            rows.append(row)
    return pd.DataFrame(rows)


def decimals(metric):
    """Vehicle counts without decimals, small numbers (stops, speed) with two, the rest with one."""
    if metric in ("throughput", "unfinished"):
        return 0
    return 2 if METRICS[metric][1] in ("m/sn", "") else 1


def fmt(x, digits=1):
    return "–" if pd.isna(x) else f"{x:.{digits}f}"


def markdown_tables(summary, warmup=WARMUP_S):
    """One table per scenario: metric | fixed | adaptive | improvement."""
    names = {"normal": "Normal trafik", "surge": "Ani yoğunluk", "lane_closure": "Şerit kapanması"}
    out = [f"<!-- experiments/analyze.py tarafından üretildi. İlk {warmup} sn ısınma süresi metriklerden çıkarıldı. -->", ""]
    for scenario, part in summary.groupby("scenario", sort=False):
        n = int(part["fixed_n"].max()), int(part["adaptive_n"].max())
        out += [f"### {names.get(scenario, scenario)} ({scenario})", "",
                f"Ortalama ± standart sapma; sabit n={n[0]}, adaptif n={n[1]} seed. "
                "İyileşme pozitifse adaptif daha iyi.", "",
                "| Metrik | Birim | Sabit | Adaptif | İyileşme % |", "|---|---|---|---|---|"]
        for _, r in part.iterrows():
            digits = decimals(r["metric"])
            cell = lambda mode: (fmt(r[f"{mode}_mean"], digits) if pd.isna(r[f"{mode}_std"])  # noqa: E731
                                 else f"{fmt(r[f'{mode}_mean'], digits)} ± {fmt(r[f'{mode}_std'], digits)}")
            out.append(f"| {r['label']} | {r['unit']} | {cell('fixed')} | {cell('adaptive')} | {fmt(r['improvement_pct'])} |")
        out.append("")
    return "\n".join(out)


def bar_chart(summary, metric, path):
    """Grouped bars: one group per scenario, fixed vs adaptive, +-std error bars, value labels."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    part = summary[summary["metric"] == metric]
    if part.empty or part[["fixed_mean", "adaptive_mean"]].isna().all().all():
        return False
    label, unit, higher_better = METRICS[metric]
    names = {"normal": "Normal", "surge": "Ani yoğunluk", "lane_closure": "Şerit kapanması"}
    fig, ax = plt.subplots(figsize=(6.4, 3.8), dpi=200)
    width, gap = 0.36, 0.02  # small surface gap between the two bars of a group
    x = range(len(part))
    for i, (mode, color, name) in enumerate([("fixed", FIXED_COLOR, "Sabit"), ("adaptive", ADAPTIVE_COLOR, "Adaptif")]):
        pos = [p + (i - 0.5) * (width + gap) for p in x]
        means, stds = part[f"{mode}_mean"].tolist(), part[f"{mode}_std"].fillna(0).tolist()
        ax.bar(pos, means, width, color=color, label=name, zorder=2)
        ax.errorbar(pos, means, yerr=stds, fmt="none", ecolor=TEXT, elinewidth=1, capsize=3, zorder=3)
        for p, m, s in zip(pos, means, stds):
            if pd.notna(m):  # value above the error bar, so the label never sits on the whisker
                ax.annotate(f"{m:.{decimals(metric)}f}", (p, m + s), xytext=(0, 3), textcoords="offset points",
                            ha="center", va="bottom", fontsize=7, color=TEXT_2, zorder=4)
    ax.set_xticks(list(x), [names.get(s, s) for s in part["scenario"]], color=TEXT)
    ax.set_ylabel(f"{label} ({unit})" if unit else label, color=TEXT, fontsize=9)
    better = "yüksek" if higher_better else "düşük"
    seeds = int(part[["fixed_n", "adaptive_n"]].max().max())
    ax.text(0, 1.13, f"{label}: sabit ve adaptif kontrol", transform=ax.transAxes, fontsize=10, color=TEXT, va="bottom")
    ax.text(0, 1.05, f"{seeds} seed ortalaması, hata çubuğu ±1 std; {better} değer daha iyi",
            transform=ax.transAxes, fontsize=7.5, color=TEXT_2, va="bottom")
    ax.grid(axis="y", color=GRID, linewidth=0.6, zorder=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(TEXT_2)
    ax.tick_params(colors=TEXT_2, labelsize=8, length=0)
    ax.set_ylim(bottom=0)
    ax.margins(y=0.15)
    ax.legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(0, -0.1), ncol=2)
    fig.savefig(path, bbox_inches="tight", pad_inches=0.15, facecolor="white")
    plt.close(fig)
    return True


# ---------------------------------------------------------------- main

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--results", default=str(ROOT / "results"), help="folder with one subfolder per run")
    p.add_argument("--out", help="where to write the outputs (default: --results)")
    p.add_argument("--warmup", type=float, default=WARMUP_S, help="warm-up seconds left out")
    p.add_argument("--no-clickhouse", action="store_true", help="tripinfo metrics only")
    a = p.parse_args(argv)
    out = Path(a.out or a.results)

    found = find_runs(a.results)
    if not found:
        raise SystemExit(f"no <scenario>_<fixed|adaptive>_s<seed>/tripinfo.xml in {a.results}")
    rows = []
    for run_id, (scenario, mode, seed) in found.items():
        rows.append({"run_id": run_id, "scenario": scenario, "mode": mode, "seed": seed,
                     **trip_metrics(Path(a.results) / run_id / "tripinfo.xml", a.warmup)})
    runs = pd.DataFrame(rows).set_index("run_id")

    gaps = None
    if not a.no_clickhouse:
        ch, gaps = clickhouse_metrics(clickhouse_query(), list(runs.index), a.warmup)
        ch = ch.reindex(columns=ch.columns.union(["first_ms", "last_ms", "duplicates"], sort=False))
        runs = runs.join(ch, how="left")
        runs = runs.join(spark_rate(Path(a.results) / "spark_progress.jsonl", ch[["first_ms", "last_ms"]]), how="left")
        missing = runs.index[runs["first_ms"].isna()].tolist()
        if missing:
            print(f"not in ClickHouse: {', '.join(missing)}")
        reused = runs.index[runs["duplicates"].fillna(0) > 0].tolist()
        if reused:
            print(f"WARNING: run_id used more than once, ClickHouse numbers mix two runs: {', '.join(reused)}")

    counts = runs.groupby(["scenario", "mode"]).size()
    print("runs per scenario and mode:\n" + counts.to_string())

    summary = summarize(runs.reset_index())
    out.mkdir(parents=True, exist_ok=True)
    runs.sort_values(["scenario", "mode", "seed"]).to_csv(out / "runs.csv")
    summary.to_csv(out / "summary.csv", index=False)
    if gaps is not None:
        gaps.to_csv(out / "continuity.csv", index=False)
    (out / "tables.md").write_text(markdown_tables(summary, a.warmup), encoding="utf-8")
    figures = out / "figures"
    figures.mkdir(exist_ok=True)
    drawn = [m for m in FIGURES if bar_chart(summary, m, figures / f"{m}.png")]
    print(f"wrote {out / 'summary.csv'}, {out / 'tables.md'} and {len(drawn)} figures in {figures}")


if __name__ == "__main__":
    sys.exit(main())
