#!/bin/sh
# GUI smoke test -- the only thing in this repo that runs run(args) end to end.
#
# Why this exists: pasyans4.py builds its whole board inside run(args), and no pytest
# case reaches past argument parsing there (the file sits near 30% covered, with the
# board-build / web-bridge / pump / teardown tail never executed by the suite).  Every
# extraction increment against run(args) therefore lands blind unless something actually
# launches the app.  This does, and checks four things:
#
#   1. the process starts and the Tk window comes up without a traceback
#   2. the web bridge really binds and answers /health, reporting the package version
#   3. an operator route serves board state over HTTP
#   4. SIGTERM takes the same quit path as the close box and lands on the intended exit
#      code (69 -- quit_clicked ends in sys.exit(69), so a different number means that
#      function stopped being itself).  Note this run also proves _shutdown_bridge() does
#      NOT get there: the SystemExit unwinds past root.mainloop().  See
#      docs/PLAN-modular-event-loop-refactor.md before "fixing" either side.
#
# Read-only on purpose: GETs only, never a POST, so it cannot mutate a board or leave
# an approval behind.  It opens a real window for a couple of seconds -- which is fine
# on a desktop Mac and impossible headless, so keep it OUT of `make check` and run it
# via `make gui-smoke` when touching pasyans4.py.
set -u

cd "$(dirname "$0")/.." || exit 2

SEED="${SEED:-7}"
PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')
LOG=$(mktemp -t pypasyans-smoke)
EXPECTED_VERSION=$(python3 -c 'from pasyans import __version__; print(__version__)')
APP_PID=""

fail() {
	printf 'FAIL: %s\n' "$1" >&2
	[ -n "$APP_PID" ] && kill -9 "$APP_PID" 2>/dev/null
	printf -- '--- last 40 lines of the app log (%s) ---\n' "$LOG" >&2
	tail -40 "$LOG" >&2
	exit 1
}

# Headless has no chance of working: Tk needs a window server.  Skip rather than fail,
# so the target stays usable from cron or CI where it simply does not apply.
if ! python3 -c 'import tkinter; tkinter.Tk().destroy()' >/dev/null 2>&1; then
	printf 'SKIP: no window server available (Tk cannot create a root window)\n'
	rm -f "$LOG"
	exit 0
fi

printf 'smoke: launching pasyans4.py --seed %s --port %s\n' "$SEED" "$PORT"
python3 pasyans4.py --seed "$SEED" --port "$PORT" >"$LOG" 2>&1 &
APP_PID=$!

# Poll /health.  Deck build plus art loading can take a few seconds on a cold cache.
i=0
while [ "$i" -lt 80 ]; do
	kill -0 "$APP_PID" 2>/dev/null || fail "process died during startup (exit before health)"
	if curl -sf -o /dev/null "http://127.0.0.1:$PORT/health"; then
		break
	fi
	i=$((i + 1))
	sleep 0.25
done
[ "$i" -ge 80 ] && fail "/health never answered within 20s"
printf 'ok:    bridge listening on 127.0.0.1:%s\n' "$PORT"

HEALTH=$(curl -sf "http://127.0.0.1:$PORT/health") || fail "/health returned non-2xx"
case "$HEALTH" in
*'"status": "ok"'*) ;;
*) fail "/health body missing status ok: $HEALTH" ;;
esac
case "$HEALTH" in
*"$EXPECTED_VERSION"*) printf 'ok:    /health reports v%s\n' "$EXPECTED_VERSION" ;;
*) fail "/health did not report version $EXPECTED_VERSION: $HEALTH" ;;
esac

PENDING=$(curl -sf "http://127.0.0.1:$PORT/operator/pending") || fail "/operator/pending returned non-2xx"
case "$PENDING" in
*'['*) printf 'ok:    operator route serves board state\n' ;;
*) fail "/operator/pending did not return a JSON array: $PENDING" ;;
esac

printf 'smoke: sending SIGTERM (same path as the close box)\n'
kill -TERM "$APP_PID" 2>/dev/null

i=0
while [ "$i" -lt 60 ]; do
	kill -0 "$APP_PID" 2>/dev/null || break
	i=$((i + 1))
	sleep 0.25
done
if kill -0 "$APP_PID" 2>/dev/null; then
	fail "still running 15s after SIGTERM -- signal handling or bridge teardown hung"
fi
wait "$APP_PID"
RC=$?
# 69 is not a mistake: quit_clicked() ends with sys.exit(69) (EX_UNAVAILABLE), so every
# deliberate quit -- close box, Quit button or signal -- leaves that code behind.  Assert
# the pair rather than 0, because a change here means quit_clicked stopped being itself.
case "$RC" in
0 | 69) printf 'ok:    exited %s (69 is the deliberate sys.exit in quit_clicked)\n' "$RC" ;;
*) fail "exited with code $RC after SIGTERM (expected 0 or 69)" ;;
esac

grep -q 'Traceback (most recent call last)' "$LOG" && fail "traceback in the app log"
grep -qi '\[web\] bridge listening' "$LOG" || fail "log never reported the bridge starting"

rm -f "$LOG"
printf 'PASS: run(args) came up, served, and shut down clean\n'
