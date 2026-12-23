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

exec "$GUI" -c "sumo/scenarios/$SCENARIO/$SCENARIO.sumocfg" \
  -a sumo/network/tls_programs.add.xml,sumo/network/detectors.add.xml,sumo/gui/background.add.xml,sumo/gui/labels.add.xml \
  --gui-settings-file sumo/gui/sunum.view.xml --delay 50 "${@:2}"
