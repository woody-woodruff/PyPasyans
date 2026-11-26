#!/usr/bin/env python3
"""utils/tests/test_integration.py -- end-to-end integration tests (backlog P2).

These chain the real components together rather than exercising one function in
isolation:

  * the board-model fixtures from ``conftest`` produce correctly-shaped,
    fillable boards at 2x2 / 3x3 / full-5x5 sizes;
  * a full remote session -- pair -> approve -> GET /board -> POST /op ->
    GET /board -- bumps the board version exactly once per accepted op;
  * two concurrent sessions observe a consistent, shared board: an op applied
    through one token is visible (via the version counter) through the other.

Match-locking itself is covered exhaustively by the Hypothesis property tests
in ``test_properties.py``; here we only assert the HTTP surface faithfully
reflects model state, which is the integration concern.

Run from anywhere:
    python3 -m pytest utils/tests/test_integration.py -v
"""

import json
import pathlib
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
	sys.path.insert(0, str(ROOT))

from pasyans.deck import UNSET_CARD


def _get(url, token=None):
	req = urllib.request.Request(url)
	if token:
		req.add_header("x-auth-token", token)
	try:
		with urllib.request.urlopen(req, timeout=5) as resp:
			return resp.status, json.loads(resp.read())
	except urllib.error.HTTPError as exc:
		return exc.code, {}


def _post(url, body, token=None):
	data = json.dumps(body).encode() if body is not None else b""
	req = urllib.request.Request(url, method="POST", data=data)
	req.add_header("Content-Type", "application/json")
	if token:
		req.add_header("x-auth-token", token)
	try:
		with urllib.request.urlopen(req, timeout=5) as resp:
			raw = resp.read()
			return resp.status, (json.loads(raw) if raw else {})
	except urllib.error.HTTPError as exc:
		raw = exc.read()
		try:
			payload = json.loads(raw) if raw else {}
		except json.JSONDecodeError:
			payload = {"raw": raw.decode(errors="replace")}
		return exc.code, payload


# --------------------------------------------------------------------------- #
# Board-model fixtures (P3) exercised end to end.
# --------------------------------------------------------------------------- #
def test_deck_fixtures_have_expected_shape(deck_2x2, deck_3x3, deck_full):
	assert deck_2x2.spread.shape == (2, 2)
	assert deck_3x3.spread.shape == (3, 3)
	assert deck_full.spread.shape == (5, 5)
	for model in (deck_2x2, deck_3x3, deck_full):
		assert (model.spread == UNSET_CARD).all()  # starts empty


def test_click_fills_cells_and_can_fill_whole_board():
	# A deck sized to the board lets every cell be filled exactly once.
	from pasyans.deck import CardDataGenerator
	from pasyans.model import BoardModel

	card_list = CardDataGenerator(deck_size=25, edge_range=10, allow_duplicates=False).generate()
	board = BoardModel(card_list, 5, 5)
	for x in range(5):
		for y in range(5):
			board.click(x, y)
	assert (board.spread != UNSET_CARD).all()
	board.find_matches()  # must not raise on a full board


# --------------------------------------------------------------------------- #
# Full remote session over the real HTTP surface.
# --------------------------------------------------------------------------- #
def test_full_session_pair_approve_op_roundtrip(approve, live_board_server):
	_store, base, _model = live_board_server
	token = approve()

	status, board = _get(f"{base}/board", token)
	assert status == 200
	assert board["version"] == 0
	assert isinstance(board["board"], list)

	status, body = _post(f"{base}/op", {"op": "rotate_ccw", "x": 0, "y": 0}, token)
	assert status == 200
	assert body["queued"] is True  # safe-kept; the app's loop plays it

	# Until the app drains, the authoritative board has not moved.
	_status_mid, board_mid = _get(f"{base}/board", token)
	assert board_mid["version"] == 0

	# Simulate the app's event loop (what _drain_web_clicks does on the Tk
	# thread): take each queued click and play it through the model.
	for x, y in _store.take_clicks():
		_model.click(x, y)

	status, board2 = _get(f"{base}/board", token)
	assert status == 200
	assert board2["version"] == 1  # exactly one bump for one accepted op


def test_unauthenticated_board_is_rejected(live_board_server):
	_store, base, _model = live_board_server
	status, _body = _get(f"{base}/board")  # no bearer token
	assert status in (401, 403)


# --------------------------------------------------------------------------- #
# Concurrent sessions share one authoritative board.
# --------------------------------------------------------------------------- #
def test_concurrent_sessions_see_shared_version(approve, live_board_server):
	_store, base, _model = live_board_server
	token_a = approve()
	token_b = approve()

	_status_a, board_a = _get(f"{base}/board", token_a)
	_status_b, board_b = _get(f"{base}/board", token_b)
	assert board_a["version"] == board_b["version"]  # both start in sync

	# An op applied through session A must be visible to session B.
	status, _body = _post(f"{base}/op", {"op": "rotate_ccw", "x": 1, "y": 0}, token_a)
	assert status == 200

	# The app's loop plays the queued click (see _drain_web_clicks)...
	for x, y in _store.take_clicks():
		_model.click(x, y)

	_status_b2, board_b2 = _get(f"{base}/board", token_b)
	assert board_b2["version"] == board_a["version"] + 1


if __name__ == "__main__":
	import pytest

	raise SystemExit(pytest.main([__file__, "-v"]))
