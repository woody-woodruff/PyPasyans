"""
utils.tests.test_webserver -- tests for the embedded web bridge.

Covers the ``PairingStore`` identity logic and the HTTP surface across the
implemented phases: the pairing page, ``POST /pair`` minting a *pending* token,
the localhost-only operator approve/deny routes, the approval gate on data
routes (Phase 1), the ``GET /board`` payload + SSE stream (Phase 2), and the
single ``POST /op rotate_ccw`` mutation (Phase 3).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from pasyans.webserver import (
	APPROVED,
	DEFAULT_SESSION_TTL,
	DENIED,
	PENDING,
	PairingStore,
	RateLimiter,
	start_server,
)

# --------------------------------------------------------------------------- #
# PairingStore (pure logic)
# --------------------------------------------------------------------------- #


def test_pair_mints_pending_client():
	store = PairingStore()
	client = store.pair("alice", "10.0.0.5")
	assert client.status == PENDING
	assert client.name == "alice"
	assert client.ip == "10.0.0.5"
	assert len(client.token) >= 32
	assert store.is_approved(client.token) is False


def test_approve_grants_access():
	store = PairingStore()
	client = store.pair("bob", "10.0.0.6")
	got = store.approve(client.token)
	assert got is client
	assert client.status == APPROVED
	assert store.is_approved(client.token) is True


def test_deny_blocks_access():
	store = PairingStore()
	client = store.pair("carol", "10.0.0.7")
	store.deny(client.token)
	assert client.status == DENIED
	assert store.is_approved(client.token) is False


def test_unknown_token_is_not_approved():
	store = PairingStore()
	assert store.is_approved(None) is False
	assert store.is_approved("") is False
	assert store.is_approved("nope") is False
	assert store.approve("nope") is None
	assert store.deny("nope") is None


def test_pending_and_approved_snapshots():
	store = PairingStore()
	store.pair("a", "1.1.1.1")
	b = store.pair("b", "1.1.1.2")
	store.approve(b.token)
	assert {c.name for c in store.pending()} == {"a"}
	assert {c.name for c in store.approved()} == {"b"}


def test_replies_are_isolated_per_client():
	# Operator replies are keyed by token: a reply queued for one client must
	# never surface in another's queue (D14 -- no cross-client leakage).
	store = PairingStore()
	a = store.pair("alice", "10.0.0.1")
	b = store.pair("bob", "10.0.0.2")
	store.approve(a.token)
	store.approve(b.token)

	assert store.queue_reply(a.token, "hi alice") is True
	assert store.queue_reply(b.token, "hi bob") is True

	# Each client drains only its own reply, in order.
	assert store.take_replies(a.token) == ["hi alice"]
	assert store.take_replies(b.token) == ["hi bob"]

	# Draining is destructive: a second take is empty for both.
	assert store.take_replies(a.token) == []
	assert store.take_replies(b.token) == []


def test_queue_reply_unknown_token_is_noop():
	store = PairingStore()
	a = store.pair("alice", "10.0.0.1")
	store.approve(a.token)
	# An unknown token is rejected and nothing is queued for the real client.
	assert store.queue_reply("nope", "leak?") is False
	assert store.take_replies(a.token) == []


# --------------------------------------------------------------------------- #
# HTTP helpers + fixtures
# --------------------------------------------------------------------------- #


def _post(url, payload):
	data = json.dumps(payload).encode("utf-8")
	req = urllib.request.Request(url, data=data, headers={"content-type": "application/json"})
	try:
		with urllib.request.urlopen(req) as resp:
			return resp.status, json.loads(resp.read().decode("utf-8"))
	except urllib.error.HTTPError as e:
		return e.code, json.loads(e.read().decode("utf-8"))


def _get(url, token=None):
	req = urllib.request.Request(url)
	if token:
		req.add_header("x-auth-token", token)
	try:
		with urllib.request.urlopen(req) as resp:
			return resp.status, resp.read().decode("utf-8")
	except urllib.error.HTTPError as e:
		return e.code, e.read().decode("utf-8")


def _read_sse_data(resp):
	"""Read the next ``data:`` line, skipping preamble (retry:, keep-alive
	comments) and the blank line that terminates the previous frame."""
	line = resp.readline().decode("utf-8")
	while not line.startswith("data: "):
		line = resp.readline().decode("utf-8")
	return json.loads(line[len("data: ") :].strip())


def _post_with_token(url, token, payload):
	req = urllib.request.Request(
		url,
		data=json.dumps(payload).encode("utf-8"),
		headers={"content-type": "application/json"},
	)
	req.add_header("x-auth-token", token)
	try:
		with urllib.request.urlopen(req) as resp:
			return resp.status, resp.read().decode("utf-8")
	except urllib.error.HTTPError as e:
		return e.code, e.read().decode("utf-8")


@pytest.fixture
def server():
	store = PairingStore()
	httpd = start_server(store, 0)  # port 0 -> ephemeral
	base = f"http://127.0.0.1:{httpd.server_address[1]}"
	try:
		yield store, base
	finally:
		httpd.shutdown()
		httpd.server_close()


# --------------------------------------------------------------------------- #
# Phase 1: pairing + operator routes
# --------------------------------------------------------------------------- #


def test_index_serves_pairing_page(server):
	_store, base = server
	code, body = _get(f"{base}/")
	assert code == 200
	assert "Pasyans" in body


def test_pair_returns_pending_id(server):
	store, base = server
	code, data = _post(f"{base}/pair", {"name": "dave"})
	assert code == 200
	assert data["status"] == PENDING
	assert store.get(data["id"]) is not None


def test_pair_requires_name(server):
	_store, base = server
	code, _data = _post(f"{base}/pair", {"name": "   "})
	assert code == 400


def test_data_route_blocked_until_approved(server):
	store, base = server
	store.open_session()  # open the master door so we test the approval gate
	_code, data = _post(f"{base}/pair", {"name": "erin"})
	token = data["id"]
	# Pending token cannot read the board.
	code, _ = _get(f"{base}/board", token=token)
	assert code == 401
	# Approve via the localhost operator route, then it is no longer 401.
	acode, _ = _post(f"{base}/operator/approve", {"id": token})
	assert acode == 200
	code, _ = _get(f"{base}/board", token=token)
	assert code == 503  # approved, but no board attached to this test server


def test_operator_route_lists_pending(server):
	_store, base = server
	_post(f"{base}/pair", {"name": "frank"})
	_code, body = _get(f"{base}/operator/pending")
	names = [c["name"] for c in json.loads(body)["pending"]]
	assert "frank" in names


def test_unknown_token_approve_is_404(server):
	_store, base = server
	code, _ = _post(f"{base}/operator/approve", {"id": "bogus"})
	assert code == 404


# --------------------------------------------------------------------------- #
# Phase 2: board payload + SSE (server attached to a real BoardModel)
# --------------------------------------------------------------------------- #


def _model():
	import numpy as np

	from pasyans.model import BoardModel

	cl = np.array([[1, 2, 3, 4]] * 4, dtype=np.byte)
	return BoardModel(cl, 2, 2)


@pytest.fixture
def board_server():
	store = PairingStore()
	store.open_session()  # operator has opened the door (gate tested separately)
	model = _model()
	httpd = start_server(store, 0, model=model)
	base = f"http://127.0.0.1:{httpd.server_address[1]}"
	try:
		yield store, base, model
	finally:
		httpd.shutdown()
		httpd.server_close()


def _approve(store, base, name="gina", allow_edits=True, allow_play=True):
	_code, data = _post(f"{base}/pair", {"name": name})
	token = data["id"]
	_post(f"{base}/operator/approve", {"id": token, "allow_edits": allow_edits, "allow_play": allow_play})
	return token


def test_board_returns_payload_when_approved(board_server):
	store, base, model = board_server
	token = _approve(store, base)
	code, body = _get(f"{base}/board", token=token)
	assert code == 200
	payload = json.loads(body)
	assert payload["version"] == model.version
	assert payload["grid_cols"] == 2
	assert payload["grid_rows"] == 2
	assert len(payload["board"]) == 4  # 2x2 cells


def test_bearer_authorization_header_accepted(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	# The plan's Authorization: Bearer transport works alongside X-Auth-Token.
	req = urllib.request.Request(f"{base}/board")
	req.add_header("authorization", f"Bearer {token}")
	with urllib.request.urlopen(req) as resp:
		assert resp.status == 200
		assert json.loads(resp.read().decode("utf-8"))["can_edit"] is True


def test_bearer_header_beats_stale_query(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	# A valid Bearer header wins even if the query token is junk.
	req = urllib.request.Request(f"{base}/board?token=nope")
	req.add_header("authorization", f"Bearer {token}")
	with urllib.request.urlopen(req) as resp:
		assert resp.status == 200


def test_board_payload_reports_can_edit(board_server):
	store, base, _model = board_server
	# An editor token sees can_edit=True; a read-only token sees False.
	editor = _approve(store, base, name="ed", allow_edits=True)
	watcher = _approve(store, base, name="watch", allow_edits=False)
	ed_payload = json.loads(_get(f"{base}/board", token=editor)[1])
	watch_payload = json.loads(_get(f"{base}/board", token=watcher)[1])
	assert ed_payload["can_edit"] is True
	assert watch_payload["can_edit"] is False


def test_board_blocked_until_approved(board_server):
	_store, base, _model = board_server
	_code, data = _post(f"{base}/pair", {"name": "hank"})
	code, _ = _get(f"{base}/board", token=data["id"])
	assert code == 401


def test_board_version_tracks_model_changes(board_server):
	store, base, model = board_server
	token = _approve(store, base)
	before = json.loads(_get(f"{base}/board", token=token)[1])["version"]
	model.click(0, 0)  # draws a card -> bumps version
	after = json.loads(_get(f"{base}/board", token=token)[1])["version"]
	assert after == before + 1


def test_events_sse_pushes_version(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	# Open the SSE stream and read the first event frame.
	resp = urllib.request.urlopen(f"{base}/events?token={token}", timeout=5)
	try:
		event = _read_sse_data(resp)
		assert "version" in event
	finally:
		resp.close()


def test_events_sse_frame_carries_full_board(board_server):
	# The push channel streams the whole /board payload so the browser renders
	# a frame without a follow-up GET (the streamlined LAN flow).
	store, base, _model = board_server
	token = _approve(store, base)
	resp = urllib.request.urlopen(f"{base}/events?token={token}", timeout=5)
	try:
		event = _read_sse_data(resp)
		# Same shape as GET /board (the real model's board_dict adds `cells`;
		# the stub here only guarantees `board`).
		assert "board" in event
		assert "version" in event
	finally:
		resp.close()


def test_events_sse_pushes_on_notify(board_server):
	# Event-driven push: when the app signals that a change settled (faces
	# composited, canvas repainted), the watcher emits the new board at once.
	store, base, model = board_server
	token = _approve(store, base)
	resp = urllib.request.urlopen(f"{base}/events?token={token}", timeout=5)
	try:
		first = _read_sse_data(resp)
		assert first["version"] == model.version
		model.click(0, 0)  # the app plays the click...
		store.notify_changed()  # ...and signals it is done
		pushed = _read_sse_data(resp)
		assert pushed["version"] == model.version
	finally:
		resp.close()


# --------------------------------------------------------------------------- #
# Phase 3: the single web mutation (POST /op rotate_ccw)
# --------------------------------------------------------------------------- #


def test_op_blocked_until_approved(board_server):
	_store, base, _model = board_server
	_code, _data = _post(f"{base}/pair", {"name": "ivy"})
	code, _ = _post_with_token(f"{base}/op", "not-approved", {"op": "rotate_ccw", "x": 0, "y": 0})
	assert code == 403  # not permitted to edit (covers unapproved + read-only)


def test_op_enqueue_click_for_app_loop(board_server):
	store, base, model = board_server
	token = _approve(store, base)
	before = model.version
	code, body = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 0, "y": 0})
	assert code == 200
	payload = json.loads(body)
	assert payload["ok"] is True and payload["queued"] is True
	# The server never mutates the model: the click waits in the queue for the
	# app's event loop, where click_card handles it exactly like a local click
	# (face built, canvas redrawn, browsers pushed).
	assert model.version == before
	assert int(model.spread[0, 0]) == -1  # still UNSET_CARD
	assert store.take_clicks() == [(0, 0)]


def test_op_rejects_unknown_op(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	code, body = _post_with_token(f"{base}/op", token, {"op": "move", "x": 0, "y": 0})
	assert code == 400
	assert "unsupported op" in json.loads(body)["error"]


def test_op_rejects_out_of_bounds(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	code, body = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 9, "y": 9})
	assert code == 400
	assert "out of bounds" in json.loads(body)["error"]


def test_op_rejects_bad_coords(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	code, _body = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": "a", "y": 0})
	assert code == 400


def test_readonly_friend_can_watch_but_not_edit(board_server):
	store, base, _model = board_server
	token = _approve(store, base, name="watcher", allow_edits=False, allow_play=False)
	# Read-only friend can read the board...
	assert _get(f"{base}/board", token=token)[0] == 200
	# ...but cannot turn cards. A friend with neither right is stopped at the
	# /op route gate ("not permitted") before the per-cell play/edit decision.
	code, body = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 0, "y": 0})
	assert code == 403
	assert "permitted" in json.loads(body)["error"]


def test_play_only_friend_can_draw_but_not_turn(board_server):
	store, base, model = board_server
	token = _approve(store, base, name="player", allow_edits=False, allow_play=True)
	# An empty slot is a play -> allowed.
	code, _ = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 0, "y": 0})
	assert code == 200
	# The app's loop plays the queued click (see _drain_web_clicks), so the
	# slot becomes occupied...
	for x, y in store.take_clicks():
		model.click(x, y)
	# Now (0,0) is occupied -> turning it needs edit rights, which this friend lacks.
	code, body = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 0, "y": 0})
	assert code == 403
	assert "edit" in json.loads(body)["error"]


def test_edit_only_friend_can_turn_but_not_draw(board_server):
	store, base, model = board_server
	token = _approve(store, base, name="editor", allow_edits=True, allow_play=False)
	# Occupy (0,0) first via the model directly (the operator's own deal).
	model.click(0, 0)
	# Turning the occupied card is allowed...
	code, _ = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 0, "y": 0})
	assert code == 200
	# ...but drawing into an empty slot (1,1) needs play rights, which this friend lacks.
	code, body = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 1, "y": 1})
	assert code == 403
	assert "play" in json.loads(body)["error"]


def test_board_payload_reports_can_play(board_server):
	store, base, _model = board_server
	player = _approve(store, base, name="pl", allow_edits=False, allow_play=True)
	payload = json.loads(_get(f"{base}/board", token=player)[1])
	assert payload["can_play"] is True
	assert payload["can_edit"] is False


def test_approve_route_reports_allow_edits(board_server):
	store, base, _model = board_server
	_code, data = _post(f"{base}/pair", {"name": "editor"})
	code, body = _post(f"{base}/operator/approve", {"id": data["id"], "allow_edits": True})
	assert code == 200
	assert body["allow_edits"] is True
	assert store.can_edit(data["id"]) is True


# --------------------------------------------------------------------------- #
# Operator session gate (interactive user opens the door first)
# --------------------------------------------------------------------------- #


def test_session_closed_by_default():
	assert PairingStore().is_open() is False


def test_data_routes_locked_until_session_open(board_server):
	store, base, _model = board_server
	store.close_session()  # operator closed the master door
	token = _approve(store, base)  # approved, but session still closed
	# Even an approved token sees nothing while the door is closed.
	assert _get(f"{base}/board", token=token)[0] == 423
	assert _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 0, "y": 0})[0] == 423


def test_open_session_localhost_only(board_server):
	store, base, _model = board_server
	# Loopback (our test client) can open it.
	store.close_session()
	code, body = _post(f"{base}/operator/open", {})
	assert code == 200
	assert body["open"] is True
	assert store.is_open() is True


def test_open_session_unlocks_approved_client(board_server):
	store, base, model = board_server
	token = _approve(store, base)
	_post(f"{base}/operator/open", {})
	# Now the approved token can read the board and mutate it.
	code, body = _get(f"{base}/board", token=token)
	assert code == 200
	assert json.loads(body)["version"] == model.version
	ocode, _ = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 0, "y": 0})
	assert ocode == 200


def test_close_session_relocks_everyone(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	_post(f"{base}/operator/open", {})
	assert _get(f"{base}/board", token=token)[0] == 200
	_post(f"{base}/operator/close", {})
	assert store.is_open() is False
	assert _get(f"{base}/board", token=token)[0] == 423


def test_unapproved_still_blocked_after_open(board_server):
	_store, base, _model = board_server
	_code, data = _post(f"{base}/pair", {"name": "mallory"})
	_post(f"{base}/operator/open", {})  # door open, but mallory not approved
	assert _get(f"{base}/board", token=data["id"])[0] == 401  # approval still required


# --------------------------------------------------------------------------- #
# Card faces over HTTP (GET /card/<n>.png) — cross-thread image cache seam
# --------------------------------------------------------------------------- #

# A 1x1 transparent PNG; the provider hands these back so we exercise the route
# plumbing (gating, rot parsing, content-type) without needing real card art.
_FAKE_PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63fcffff3f0300050201000d6a0e2b0000000049454e44ae426082")


def _png_provider(card, rot):
	"""Provider stub: returns bytes for card 7 only (rot folded), else None."""
	if card == 7:
		return _FAKE_PNG
	return None


@pytest.fixture
def png_server():
	store = PairingStore()
	store.open_session()
	httpd = start_server(store, 0, model=_model(), card_png=_png_provider)
	base = f"http://127.0.0.1:{httpd.server_address[1]}"
	try:
		yield store, base
	finally:
		httpd.shutdown()
		httpd.server_close()


def _get_raw(url, token=None):
	req = urllib.request.Request(url)
	if token:
		req.add_header("x-auth-token", token)
	try:
		with urllib.request.urlopen(req) as resp:
			return resp.status, resp.headers.get("content-type"), resp.read()
	except urllib.error.HTTPError as e:
		return e.code, e.headers.get("content-type"), e.read()


def test_card_png_served_when_approved(png_server):
	store, base = png_server
	token = _approve(store, base)
	code, ctype, body = _get_raw(f"{base}/card/7.png?token={token}")
	assert code == 200
	assert ctype == "image/png"
	assert body == _FAKE_PNG


def test_card_png_rot_param(png_server):
	store, base = png_server
	token = _approve(store, base)
	# rot is accepted (folded) and does not error.
	code, _ctype, _body = _get_raw(f"{base}/card/7.png?rot=2&token={token}")
	assert code == 200


def test_card_png_not_built_is_404(png_server):
	store, base = png_server
	token = _approve(store, base)
	code, _ctype, _body = _get_raw(f"{base}/card/9.png?token={token}")
	assert code == 404


def test_card_png_bad_id_is_400(png_server):
	store, base = png_server
	token = _approve(store, base)
	code, _ctype, _body = _get_raw(f"{base}/card/nope.png?token={token}")
	assert code == 400


def test_card_png_blocked_until_approved(png_server):
	_store, base = png_server
	_code, data = _post(f"{base}/pair", {"name": "ro"})
	code, _ctype, _body = _get_raw(f"{base}/card/7.png?token={data['id']}")
	assert code == 401  # session open, but not approved


def test_card_png_locked_when_session_closed(png_server):
	store, base = png_server
	token = _approve(store, base)
	store.close_session()
	code, _ctype, _body = _get_raw(f"{base}/card/7.png?token={token}")
	assert code == 423  # master door closed


def test_card_png_readonly_friend_can_watch(png_server):
	store, base = png_server
	token = _approve(store, base, name="watcher", allow_edits=False)
	# Read-only friends may see faces (they watch the board).
	code, _ctype, _body = _get_raw(f"{base}/card/7.png?token={token}")
	assert code == 200


# --------------------------------------------------------------------------- #
# Browser clicks: the operator sees them and can answer (ask: "see a click
# message from a Browser and be able to respond").
# --------------------------------------------------------------------------- #
def test_click_is_logged_for_operator(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	code, _data = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 1, "y": 0})
	assert code == 200
	code, raw = _get(f"{base}/operator/clicks")
	assert code == 200
	click = json.loads(raw)["clicks"][-1]
	assert click["name"] == "gina" and (click["x"], click["y"]) == (1, 0)
	# The ``since`` cursor returns only what is new, so the Tk poll that shows
	# the feed never repeats a line it has already drawn.
	_code, newer = _get(f"{base}/operator/clicks?since={click['seq']}")
	assert json.loads(newer)["clicks"] == []


def test_denied_op_is_not_logged_as_a_click(board_server):
	store, base, _model = board_server
	token = _approve(store, base, allow_edits=False, allow_play=False)
	code, _data = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 0, "y": 0})
	assert code == 403
	# A rejected attempt is not a turn; recording it would put clicks in the
	# operator's feed that never happened to the board.
	assert json.loads(_get(f"{base}/operator/clicks")[1])["clicks"] == []


def test_operator_reply_reaches_that_client_over_sse(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	_post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 1, "y": 0})
	es = urllib.request.urlopen(f"{base}/events?token={token}", timeout=5)
	try:
		es.readline()  # prime: the initial version frame
		assert _post(f"{base}/operator/reply", {"id": token, "text": "nice move"})[0] == 200
		text = None
		for _ in range(40):
			line = es.readline().decode()
			if not line.startswith("event: msg"):
				continue
			# Replies are a *named* event; the page listens with
			# addEventListener('msg'), which onmessage would never see.
			text = json.loads(es.readline().decode().split("data: ", 1)[1])["text"]
			break
		assert text == "nice move"
	finally:
		es.close()


def test_operator_reply_is_per_client_over_sse(board_server):
	# Two approved clients both stream /events.  Each stream drains only its own
	# token's replies (store.take_replies(self._token())), so a reply addressed to
	# one client must never surface on the other's stream.  Positive on both
	# streams -- no reliance on asserting absence over a blocking read.
	store, base, _model = board_server
	token_a = _approve(store, base, name="alice")
	token_b = _approve(store, base, name="bob")
	es_a = urllib.request.urlopen(f"{base}/events?token={token_a}", timeout=5)
	es_b = urllib.request.urlopen(f"{base}/events?token={token_b}", timeout=5)

	def first_msg(es):
		for _ in range(40):
			if not es.readline().decode().startswith("event: msg"):
				continue
			return json.loads(es.readline().decode().split("data: ", 1)[1])["text"]
		return None

	try:
		es_a.readline()  # prime: each stream's initial version frame
		es_b.readline()
		assert _post(f"{base}/operator/reply", {"id": token_a, "text": "for alice"})[0] == 200
		assert _post(f"{base}/operator/reply", {"id": token_b, "text": "for bob"})[0] == 200
		# Each stream's reply is its own -- never the other client's.
		assert first_msg(es_a) == "for alice"
		assert first_msg(es_b) == "for bob"
	finally:
		es_a.close()
		es_b.close()


def test_operator_reply_rejects_unknown_token(board_server):
	_store, base, _model = board_server
	assert _post(f"{base}/operator/reply", {"id": "nope", "text": "hi"})[0] == 404


def test_match_details_broadcast_reaches_client_over_sse(board_server):
	# The Tk "Show Details" button calls ``store.set_details`` with structured
	# records; it is a broadcast (not a per-client reply), delivered as a *named*
	# SSE event the page reads with addEventListener('details').
	store, base, _model = board_server
	token = _approve(store, base)
	es = urllib.request.urlopen(f"{base}/events?token={token}", timeout=5)
	try:
		es.readline()  # prime: the initial version frame
		store.set_details(
			[
				{
					"card": 7,
					"name": "The Tower",
					"position": 2,
					"location": 5,
					"natural": True,
					"interpretation": "sudden change",
					"short_title": "Tower",
				}
			]
		)
		matches = None
		for _ in range(40):
			line = es.readline().decode()
			if not line.startswith("event: details"):
				continue
			matches = json.loads(es.readline().decode().split("data: ", 1)[1])["matches"]
			break
		assert matches and matches[0]["name"] == "The Tower"
		assert matches[0]["natural"] is True
		assert matches[0]["interpretation"] == "sudden change"
	finally:
		es.close()


# --------------------------------------------------------------------------- #
# Why a token was refused.  A stale token must not look like a pending request:
# both are a 401, but only "pending" is worth waiting on -- the page bounces
# every other reason back to the request-a-token page.
# --------------------------------------------------------------------------- #
def test_pending_token_reports_pending(board_server):
	store, base, _model = board_server
	tok = store.pair("gina", "127.0.0.1").token
	code, raw = _get(f"{base}/board", token=tok)
	assert code == 401
	assert json.loads(raw)["reason"] == "pending"


def test_unknown_token_is_stale_not_pending(board_server):
	_store, base, _model = board_server
	code, raw = _get(f"{base}/board", token="never-issued")
	assert code == 401
	assert json.loads(raw)["reason"] == "stale"


def test_denied_token_is_not_reported_as_pending(board_server):
	store, base, _model = board_server
	tok = _approve(store, base)
	store.deny(tok)
	code, raw = _get(f"{base}/board", token=tok)
	assert code == 401
	# "pending" here is the bug this guards: the page would wait forever.
	assert json.loads(raw)["reason"] == "denied"


def test_blocked_ip_connection_is_dropped(board_server):
	# Unlike pending/stale/denied (which return 401 + a reason), a *blocked* IP is
	# silently dropped: do_GET/do_POST close the connection with no HTTP response
	# (D14), so the request fails at the transport layer -- there is no reason body
	# to read.  (The "blocked" branch of _auth_reason is therefore unreachable over
	# HTTP; the drop happens before routing.)
	store, base, _model = board_server
	tok = _approve(store, base, name="mallory")
	store.block(tok)  # records the client IP (127.0.0.1) as blocked this session
	with pytest.raises((urllib.error.URLError, ConnectionResetError)):
		urllib.request.urlopen(f"{base}/board?token={tok}", timeout=5)


def test_approved_client_survives_server_restart():
	# Automates the plan's "pairing survives a server restart" check.  A restart
	# reuses the same PairingStore (the store outlives the HTTP server), so an
	# already-approved client keeps its token -- no re-pairing needed.
	store = PairingStore()
	store.open_session()
	model = _model()

	httpd1 = start_server(store, 0, model=model)
	base1 = f"http://127.0.0.1:{httpd1.server_address[1]}"
	token = _approve(store, base1, name="gina")
	assert _get(f"{base1}/board", token=token)[0] == 200
	httpd1.shutdown()
	httpd1.server_close()

	# Restart: a fresh HTTP server on a new port, but the SAME store.
	httpd2 = start_server(store, 0, model=model)
	base2 = f"http://127.0.0.1:{httpd2.server_address[1]}"
	try:
		# The old token is still approved on the new server.
		assert _get(f"{base2}/board", token=token)[0] == 200
		assert token in {c.token for c in store.approved()}
	finally:
		httpd2.shutdown()
		httpd2.server_close()


def test_friend_view_page_has_reply_and_details_panes(server):
	# The friend view (GET /) must ship the elements the operator's reply and the
	# match-details pane populate -- the client-side counterpart to /operator/reply
	# and the SSE msg/details events.  Static structure check (the inline JS is
	# gated separately by check_js); proves the panes are present in the served
	# page.  NOTE: the *operator*-side "recent clicks" pane + reply button have no
	# UI anywhere (Tk or web) -- only the JSON API (/operator/clicks, /operator/
	# reply) exists, and that API is covered by the click/reply tests above.
	_store, base = server
	code, body = _get(f"{base}/")
	assert code == 200
	for element in ('id="pair"', 'id="boardView"', 'id="details"', 'id="opmsg"'):
		assert element in body, f"friend-view page missing {element}"


# --- E5: per-token/per-IP rate limiting ------------------------------------


def test_rate_limiter_allows_up_to_limit():
	rl = RateLimiter(3, 10.0)
	assert [rl.allow("t", now=t) for t in (0.0, 1.0, 2.0)] == [True, True, True]
	assert rl.allow("t", now=3.0) is False


def test_rate_limiter_window_expiry():
	rl = RateLimiter(2, 5.0)
	assert rl.allow("t", now=0.0)
	assert rl.allow("t", now=1.0)
	assert rl.allow("t", now=2.0) is False
	assert rl.allow("t", now=6.0) is True
	assert rl.allow("t", now=6.5) is True
	assert rl.allow("t", now=7.0) is False


def test_rate_limiter_keys_are_independent():
	rl = RateLimiter(1, 10.0)
	assert rl.allow("a") is True
	assert rl.allow("b") is True
	assert rl.allow("a") is False


def test_rate_limiter_reset():
	rl = RateLimiter(1, 10.0)
	assert rl.allow("a") is True
	assert rl.allow("a") is False
	rl.reset()
	assert rl.allow("a") is True


def test_endpoint_rate_limits_a_flood():
	store = PairingStore()
	httpd = start_server(store, 0, rate_limit_max=3, rate_limit_window=60.0)
	base = f"http://127.0.0.1:{httpd.server_address[1]}"
	try:
		codes = []
		for _ in range(6):
			req = urllib.request.Request(base + "/")
			try:
				with urllib.request.urlopen(req, timeout=5) as resp:
					codes.append(resp.status)
			except urllib.error.HTTPError as exc:
				codes.append(exc.code)
		assert codes[:3] == [200, 200, 200]
		assert all(code == 429 for code in codes[3:])
		# /health stays exempt even while the limiter is tripped.
		with urllib.request.urlopen(urllib.request.Request(base + "/health"), timeout=5) as resp:
			assert resp.status == 200
	finally:
		httpd.shutdown()
		httpd.server_close()


# --- E4: session expiry ----------------------------------------------------


def test_default_session_ttl_is_four_hours():
	assert DEFAULT_SESSION_TTL == 14400.0
	assert PairingStore()._session_ttl == 14400.0


def test_approved_session_not_expired_within_ttl():
	store = PairingStore(session_ttl=100)
	tok = store.pair("Bob", "1.2.3.4").token
	store.approve(tok, allow_edits=True, allow_play=True)
	assert not store.is_expired(tok)
	assert store.is_approved(tok) and store.can_edit(tok) and store.can_play(tok)


def test_session_expires_after_ttl_and_gates_close():
	store = PairingStore(session_ttl=100)
	tok = store.pair("Bob", "1.2.3.4").token
	store.approve(tok, allow_edits=True, allow_play=True)
	c = store._by_token[tok]
	c.approved_at = (c.approved_at or 0.0) - 101  # simulate elapsed time past the TTL
	assert store.is_expired(tok)
	assert not store.is_approved(tok)
	assert not store.can_edit(tok)
	assert not store.can_play(tok)


def test_reapproval_refreshes_expiry():
	store = PairingStore(session_ttl=100)
	tok = store.pair("Bob", "1.2.3.4").token
	store.approve(tok)
	c = store._by_token[tok]
	c.approved_at = (c.approved_at or 0.0) - 101
	assert store.is_expired(tok)
	store.approve(tok)  # operator re-approves -> approved_at resets
	assert not store.is_expired(tok)
	assert store.is_approved(tok)


def test_is_expired_uses_injected_now():
	store = PairingStore()  # default 4h ttl
	tok = store.pair("X", "9.9.9.9").token
	store.approve(tok)
	base = store._by_token[tok].approved_at or 0.0
	assert store.is_expired(tok, now=base + DEFAULT_SESSION_TTL - 1) is False
	assert store.is_expired(tok, now=base + DEFAULT_SESSION_TTL + 1) is True


def test_unpaired_token_never_reported_expired():
	store = PairingStore(session_ttl=1)
	tok = store.pair("Y", "8.8.8.8").token  # pending, never approved
	assert store.is_expired(tok, now=store._by_token[tok].first_seen + 999999) is False
	assert store.is_approved(tok) is False


def test_events_stream_emits_session_expired_and_closes(board_server):
	store, base, _model = board_server
	token = _approve(store, base)
	req = urllib.request.Request(f"{base}/events?token={token}")
	resp = urllib.request.urlopen(req, timeout=8)
	# Force the session already-expired, then wake the watcher so it notices
	# without waiting out its poll interval.
	c = store._by_token[token]
	c.approved_at = (c.approved_at or 0.0) - (DEFAULT_SESSION_TTL + 1)
	store.notify_changed()
	saw_expired = False
	try:
		for _ in range(60):
			line = resp.readline()
			if not line:
				break
			if b"session_expired" in line:
				saw_expired = True
				break
	finally:
		resp.close()
	assert saw_expired


# --------------------------------------------------------------------------- #
# Void slots: flagged in the payload, art served through /slot/ (Tk parity)
# --------------------------------------------------------------------------- #


def _void_gif():
	"""The rain GIF bundled at ``pasyans/web/waiting-rain_61.gif``."""
	from pasyans.backs import default_void_image_path

	path = default_void_image_path()
	assert path is not None  # shipped inside the package, so always present
	return path


@pytest.fixture
def void_server():
	"""A 2x2 board with one void slot carrying its bundled rain-GIF art."""
	import numpy as np

	from pasyans.model import BoardModel

	cl = np.array([[1, 2, 3, 4]] * 4, dtype=np.byte)
	model = BoardModel(cl, 2, 2, void_cells={(1, 0)})
	store = PairingStore()
	store.open_session()
	httpd = start_server(store, 0, model=model, slot_images={(1, 0): _void_gif()})
	base = f"http://127.0.0.1:{httpd.server_address[1]}"
	try:
		yield store, base, model
	finally:
		httpd.shutdown()
		httpd.server_close()


def _cell(payload, x, y):
	return next(c for c in payload["board"] if c["x"] == x and c["y"] == y)


def test_board_payload_flags_void_cells(void_server):
	store, base, _model = void_server
	token = _approve(store, base)
	_code, body = _get(f"{base}/board", token=token)
	payload = json.loads(body)
	assert _cell(payload, 1, 0)["void"] is True
	# Every other slot stays in play.
	assert [_cell(payload, x, y)["void"] for x, y in ((0, 0), (0, 1), (1, 1))] == [False] * 3


def test_board_payload_gives_void_cell_its_slot_url(void_server):
	# The browser can only paint a void's art if the payload points at it; this
	# is what keeps the web board from showing a void as an ordinary back.
	store, base, _model = void_server
	token = _approve(store, base)
	_code, body = _get(f"{base}/board", token=token)
	assert _cell(payload := json.loads(body), 1, 0).get("slot") == "/slot/1/0"
	assert "slot" not in _cell(payload, 0, 0)


def test_slot_route_serves_void_art_bytes(void_server):
	"""``GET /slot/<x>/<y>`` returns the same bytes the Tk app paints."""
	store, base, _model = void_server
	token = _approve(store, base)
	req = urllib.request.Request(f"{base}/slot/1/0.png?token={token}")
	with urllib.request.urlopen(req) as resp:
		body = resp.read()
		content_type = resp.headers.get_content_type()
	assert content_type == "image/gif"
	assert body == _void_gif().read_bytes()


def test_click_on_void_is_queued_verbatim_not_filtered(void_server):
	# Deciding that a void is out of play belongs to the model (which the Tk pump
	# drives), not to the wire: the bridge queues the click exactly as it would
	# for any other cell.  Pinned so nobody "helpfully" drops void clicks
	# server-side, which would silently swallow them from the operator's log.
	store, base, model = void_server
	token = _approve(store, base)
	before = model.version
	code, body = _post_with_token(f"{base}/op", token, {"op": "rotate_ccw", "x": 1, "y": 0})
	assert code == 200
	payload = json.loads(body)
	assert payload["ok"] is True and payload["queued"] is True
	assert store.take_clicks() == [(1, 0)]
	assert model.version == before  # still untouched: the app loop decides


def test_board_html_renders_voids_inert():
	"""The web board must not present a void as an ordinary face-down slot.

	Pins the client half of the contract (``make check-js`` only syntax-checks):
	void cells take their art from the payload's ``slot`` URL and get no click
	handler, while ordinary empty slots stay playable.
	"""
	from pathlib import Path

	html = (Path(__file__).resolve().parents[2] / "pasyans" / "web" / "board.html").read_text()
	assert "} else if (cell.slot) {" in html, "slot art must be gated on cell.slot"
	assert "if (cell.void) {" in html, "void cells need their own inert branch"
	assert "box.classList.add('void');" in html
	assert "} else if (cell.card === null) {" in html, "only non-void empties may be clicked"
