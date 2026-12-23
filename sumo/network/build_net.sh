#!/usr/bin/env bash
# Rebuilds network.net.xml, tls_programs.add.xml and detectors.add.xml from map.osm.
#
#   bash sumo/network/build_net.sh
#
# Needs the project virtual environment (.venv with requirements.lock installed). The SUMO inside
# it is used instead of the desktop one, so every machine runs the same netconvert.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=../..

PYTHON="$ROOT/.venv/bin/python"
[ -x "$PYTHON" ] || PYTHON="$ROOT/.venv/Scripts/python.exe"   # Windows
SUMO_HOME="$("$PYTHON" -c 'import sumo; print(sumo.SUMO_HOME)')"
export SUMO_HOME
TYPEMAP="$SUMO_HOME/data/typemap"

# Strip around Bagdat Caddesi (lon,lat corners); everything outside is dropped
CORRIDOR=29.0735,40.9657,29.0590,40.9737,29.0563,40.9722,29.0710,40.9637

# The second type file sets urban speed limits where OSM has none (the default would be 100 km/h)
"$SUMO_HOME/bin/netconvert" --osm-files map.osm -o network.net.xml \
  --type-files "$TYPEMAP/osmNetconvert.typ.xml,$TYPEMAP/osmNetconvertUrbanDe.typ.xml" \
  --keep-edges.in-geo-boundary "$CORRIDOR" \
  --geometry.remove --roundabouts.guess --ramps.guess \
  --junctions.join --tls.guess-signals --tls.discard-simple --tls.join \
  --tls.default-type static --keep-edges.by-vclass passenger \
  --remove-edges.isolated --no-turnarounds --output.street-names

"$PYTHON" generate_tls_programs.py

# One E2 detector per lane entering a traffic light. They are read through TraCI, so no output file
read -r LENGTH <<< "$("$PYTHON" -c 'import yaml; print(yaml.safe_load(open("../../config/network.yaml", encoding="utf-8"))["detectors"]["length_m"])')"
"$PYTHON" "$SUMO_HOME/tools/output/generateTLSE2Detectors.py" \
  -n network.net.xml -l "$LENGTH" -f 3600 -r /dev/null -o detectors.add.xml

# Buildings, parks and trees for sumo-gui only (sumo/gui); the simulation does not read them
"$SUMO_HOME/bin/polyconvert" --net-file network.net.xml --osm-files map.osm \
  --type-file ../gui/background.typ.xml --discard -o ../gui/background.add.xml

# Remove the header comments: they hold a timestamp and local paths
"$PYTHON" - <<'PY'
import re
for name in ("network.net.xml", "detectors.add.xml", "../gui/background.add.xml"):
    text = open(name, encoding="utf-8").read()
    text = re.sub(r"<!--.*?-->\s*", "", text, count=1, flags=re.S)
    open(name, "w", encoding="utf-8", newline="\n").write(text)
PY
echo "Built network.net.xml, tls_programs.add.xml, detectors.add.xml, ../gui/background.add.xml"
