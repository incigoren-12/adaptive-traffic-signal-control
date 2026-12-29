#!/usr/bin/env bash
# Starts the whole loop and one run you can watch in sumo-gui, with Grafana in the browser.
#
#   bash demo.sh                  # surge, adaptive control
#   bash demo.sh lane_closure     # normal, surge or lane_closure
#   bash demo.sh surge fixed      # the same scenario with the fixed plan, for comparison
#   bash demo.sh stop             # stops the containers
#
# Needs Docker running and the project venv (.venv, see README).
set -euo pipefail
cd "$(dirname "$0")"

if [ "${1:-}" = "stop" ]; then
  docker compose down
  exit 0
fi

# Ports and SIM_SPEED from .env, the same values the containers use
set -a; . ./.env; set +a

# Own names: .env also sets SCENARIO, MODE and RUN_ID
DEMO_SCENARIO="${1:-surge}"
DEMO_MODE="${2:-adaptive}"
# A new name every time: a finished run's name cannot be used again
DEMO_RUN="demo_${DEMO_SCENARIO}_${DEMO_MODE}_$(date +%m%d_%H%M%S)"

PYTHON=.venv/bin/python
[ -x "$PYTHON" ] || PYTHON=.venv/Scripts/python.exe   # Windows

echo "Starting Kafka, Spark, decision_service, ClickHouse and Grafana..."
docker compose up -d kafka kafka-init clickhouse grafana spark decision_service

# Spark is healthy once it has processed its first batches; until then windows would come late
printf "Waiting for Spark"
for _ in $(seq 60); do
  state=$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q spark)" 2>/dev/null || true)
  [ "$state" = "healthy" ] && break
  printf "."
  sleep 5
done
echo " $state"

URL="http://localhost:$GRAFANA_PORT"
if command -v open >/dev/null; then open "$URL"; elif command -v xdg-open >/dev/null; then xdg-open "$URL" >/dev/null 2>&1 || true; fi
echo "Grafana: $URL  (choose \"Son koşu (canlı)\" in the Koşu menu)"

echo "Run $DEMO_RUN: $DEMO_SCENARIO, $DEMO_MODE"
exec "$PYTHON" services/sumo_runner/runner.py --bootstrap "localhost:$KAFKA_HOST_PORT" \
  --scenario "$DEMO_SCENARIO" --mode "$DEMO_MODE" --seed 2 --sim-speed "$SIM_SPEED" \
  --run-id "$DEMO_RUN" --gui
