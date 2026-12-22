#!/usr/bin/env bash
# A5: runs every experiment with one command, one run after another.
#
#   cp .env.example .env          (once)
#   bash experiments/run_all.sh
#
# 3 scenarios x {fixed, adaptive} x seeds {1, 2, 3} = 18 runs, about 6 minutes each at
# SIM_SPEED=10. Lists come from .env (EXPERIMENT_*); a variable set in the shell wins:
#   EXPERIMENT_SEEDS=1 EXPERIMENT_SCENARIOS=surge bash experiments/run_all.sh
#
# Each run writes results/<scenario>_<mode>_s<seed>/: tripinfo.xml, run.json, runner.log.
# A run whose run.json exists is skipped, so after a break just start it again.
# To repeat a run, delete its folder. Rows that an earlier, unfinished attempt of a run left in
# ClickHouse are deleted before the run starts. More in experiments/run_all.md.
#
# In fixed mode decision_service still runs and sends commands; sumo_runner ignores them,
# so both modes have the same data pipeline and only the control differs.
set -euo pipefail

cd "$(dirname "$0")/.."
if [ ! -f .env ]; then
  echo "No .env file. Run first:  cp .env.example .env" >&2
  exit 1
fi

# Value from the shell if set, else from .env
setting() {
  local value="${!1:-}"
  if [ -z "$value" ]; then
    value="$(grep -E "^$1=" .env | tail -n 1 | cut -d= -f2-)"
  fi
  if [ -z "$value" ]; then
    echo "$1 is missing from .env (see .env.example)" >&2
    exit 1
  fi
  echo "$value"
}

# SQL in the clickhouse container, with the user and password of .env
clickhouse() {
  docker compose exec -T -e Q="$1" clickhouse sh -c \
    'clickhouse-client -u "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" -d "$CLICKHOUSE_DB" -q "$Q"'
}

# An unfinished earlier attempt of this run (stopped halfway) left rows in ClickHouse, which
# would count twice, and decision_service would skip the windows it already saw for this
# run_id. Delete the rows and restart decision_service. run_id holds no quotes: it is built
# from the lists above.
clean_earlier_attempt() {
  local run_id="$1" rows table
  rows="$(clickhouse "SELECT count() FROM raw WHERE run_id = '$run_id'")"
  if [ "$rows" = "0" ]; then
    return
  fi
  echo "== $run_id: deleting $rows rows of an earlier attempt, restarting decision_service"
  for table in raw metrics control events; do
    clickhouse "ALTER TABLE $table DELETE WHERE run_id = '$run_id' SETTINGS mutations_sync = 1"
  done
  docker compose restart decision_service
  sleep 10  # until its Kafka consumer has its partitions
}

scenarios="$(setting EXPERIMENT_SCENARIOS | tr ',' ' ')"
modes="$(setting EXPERIMENT_MODES | tr ',' ' ')"
seeds="$(setting EXPERIMENT_SEEDS | tr ',' ' ')"
pause="$(setting EXPERIMENT_PAUSE_S)"

total=0
for s in $scenarios; do for m in $modes; do for seed in $seeds; do total=$((total + 1)); done; done; done
echo "== $total runs: scenarios [$scenarios], modes [$modes], seeds [$seeds]"

echo "== Starting Kafka, Spark, ClickHouse, Grafana and decision_service (waits until healthy)"
docker compose up -d --build --wait kafka clickhouse grafana spark decision_service
docker compose build sumo_runner

started=$(date +%s)
n=0
done_runs=0
for scenario in $scenarios; do
  for seed in $seeds; do
    for mode in $modes; do
      n=$((n + 1))
      run_id="${scenario}_${mode}_s${seed}"
      out="results/$run_id"
      if [ -f "$out/run.json" ]; then
        echo "== [$n/$total] $run_id: already done, skipped"
        done_runs=$((done_runs + 1))
        continue
      fi
      echo "== [$n/$total] $run_id: started $(date +%H:%M:%S)"
      clean_earlier_attempt "$run_id"
      mkdir -p "$out"
      docker compose run --rm --no-deps \
        -e SCENARIO="$scenario" -e MODE="$mode" -e SEED="$seed" -e RUN_ID="$run_id" \
        sumo_runner 2>&1 | tee "$out/runner.log"
      if [ ! -f "$out/run.json" ] || [ ! -s "$out/tripinfo.xml" ]; then
        echo "== $run_id failed: no run.json or tripinfo.xml in $out (see $out/runner.log)" >&2
        exit 1
      fi
      done_runs=$((done_runs + 1))
      sleep "$pause"
    done
  done
done

minutes=$(( ($(date +%s) - started) / 60 ))
echo "== All $done_runs runs are in results/ ($minutes min). The services keep running;"
echo "   stop them with:  docker compose down"
