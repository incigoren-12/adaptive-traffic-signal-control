#!/usr/bin/env bash
# Watches a scenario in sumo-gui with buildings, junction names (J1..J4) and the plan each
# junction is running. Signals follow the fixed plan here; for adaptive control use
# runner.py --gui (see README).
#
#   bash sumo/gui/izle.sh surge          # normal, surge or lane_closure
set -euo pipefail
cd "$(dirname "$0")/../.."
SCENARIO="${1:-surge}"

# The SUMO of the project venv; a separately installed sumo-gui may not draw on macOS
GUI=.venv/bin/sumo-gui
[ -x "$GUI" ] || GUI=.venv/Scripts/sumo-gui.exe   # Windows
[ -x "$GUI" ] || GUI=sumo-gui

DIR="sumo/scenarios/$SCENARIO"
CFG="$DIR/$SCENARIO.sumocfg"
[ -f "$CFG" ] || { echo "scenario not found: $CFG (normal, surge or lane_closure)"; exit 1; }

# -a replaces the scenario's additional files, so they are passed again (lane_closure's closure
# is one of them), followed by the buildings and junction names
ADD=""
IFS=, read -ra FILES <<< "$(sed -n 's/.*<additional-files value="\([^"]*\)".*/\1/p' "$CFG")"
for f in "${FILES[@]}"; do ADD="$ADD$DIR/$f,"; done
ADD="${ADD}sumo/gui/background.add.xml,sumo/gui/labels.add.xml"

exec "$GUI" -c "$CFG" -a "$ADD" \
  --gui-settings-file sumo/gui/sunum.view.xml --delay 50 "${@:2}"
