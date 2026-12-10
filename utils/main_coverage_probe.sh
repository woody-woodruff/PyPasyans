#!/usr/bin/env bash
# How much of the pasyans4 entry body does each verification layer actually execute?
# Prints the per-layer figures that PLAN-modular-event-loop-refactor.md section 14 quotes.
#
#   ./utils/main_coverage_probe.sh
#
# Two layers, measured separately then unioned:
#   1. `pytest` -- which drives coverage itself (addopts carries --cov), so it must NOT be
#      wrapped in `coverage run`; doing that yields an empty result set.
#   2. one real GUI launch under `coverage run`, answered on /health and closed with SIGTERM.
#      Parallel mode is switched off for this leg so the data file keeps its exact name.
# The union is computed by utils/main_anatomy.py exec, which merges data files directly.
# Needs a window server for layer 2; skips it when there is none.
set -uo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-python3}
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"; rm -f .coverage .coverage.*' EXIT

echo "== layer 1: unit tests =="
$PY -m pytest -q >/dev/null 2>&1 || true
if [ ! -f .coverage ]; then
	echo "probe: pytest produced no coverage data"
	exit 1
fi
cp .coverage "$STAGE/unit-tests"
$PY utils/main_anatomy.py exec --data="$STAGE/unit-tests" | grep -v '^==='

echo ""
echo "== layer 2: one real GUI launch =="
if ! $PY -c "import tkinter; tkinter.Tk().destroy()" 2>/dev/null; then
	echo "no window server available; cannot measure the GUI leg"
	exit 0
fi

PORT=$($PY -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1]);s.close()')
rm -f .coverage .coverage.*
COVERAGE_FILE="$STAGE/gui-launch" COVERAGE_PARALLEL=false \
	$PY -m coverage run pasyans4.py --seed 7 --port "$PORT" >/tmp/probe_gui.log 2>&1 &
GUI_PID=$!

code=000
for _ in $(seq 1 80); do
	code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "http://127.0.0.1:$PORT/health" 2>/dev/null || echo 000)
	[ "$code" = "200" ] && break
	sleep 0.25
done
if [ "$code" != "200" ]; then
	echo "probe: app never answered /health (see /tmp/probe_gui.log)"
	kill -9 "$GUI_PID" 2>/dev/null
	exit 1
fi
sleep 1
kill -TERM "$GUI_PID" 2>/dev/null
wait "$GUI_PID" 2>/dev/null
if [ ! -f "$STAGE/gui-launch" ]; then
	echo "probe: the GUI leg wrote no coverage data (see /tmp/probe_gui.log)"
	exit 1
fi
$PY utils/main_anatomy.py exec --data="$STAGE/gui-launch" | grep -v '^==='

echo ""
echo "== union of both layers =="
$PY utils/main_anatomy.py exec --data="$STAGE/unit-tests" --data="$STAGE/gui-launch" | grep -v '^==='
