"""utils/tests/conftest.py -- shared pytest fixtures (backlog item P3).

These centralise the setup that was previously copy-pasted across the test
modules.  They are consumed by ``test_integration.py`` today; migrating the
older per-file helpers onto them is a safe, mechanical follow-up (noted in the
backlog) rather than a risky big-bang refactor of an otherwise green suite.

Deviations from the backlog's wish-list, both grounded in the real code:

  * ``mock_websocket`` is **not** provided -- the webserver speaks HTTP + SSE,
    not a raw WebSocket, so there is no ``handle_message`` to mock.  The live
    ``live_board_server`` fixture below is the real integration surface.
  * ``tmp_cards_dir`` is deferred -- the compose tests already build their own
    throwaway card directories and nothing in the integration path needs one.

Run from anywhere:
    python3 -m pytest utils/tests/ -v
"""

import pathlib
import random
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
	sys.path.insert(0, str(ROOT))

from pasyans.model import BoardModel

#: A small deck whose edges are shared so adjacent placements can match.
#: Each row is [top, right, bottom, left].
MATCHABLE_EDGES = [
	[1, 2, 3, 4],
	[5, 3, 6, 2],
	[2, 6, 1, 3],
	[4, 1, 2, 5],
	[3, 4, 5, 6],
	[6, 5, 4, 1],
]


@pytest.fixture
def card_list():
	"""Factory: build a ``(n, 4)`` byte card_list matrix from a list of edges.

	Usage::

	    def test_x(card_list):
	        cl = card_list([[1, 2, 3, 4], [5, 6, 7, 8]])
	"""

	def _make(edges):
		return np.array(edges, dtype=np.byte)

	return _make


@pytest.fixture
def matchable_edges():
	"""A shared, match-friendly edge table (list of ``[top, right, bottom, left]``)."""
	return [list(row) for row in MATCHABLE_EDGES]


def _board(rows, cols, seed=42):
	"""Build a deterministic ``BoardModel`` of the given size from the shared deck."""
	random.seed(seed)
	cl = np.array(MATCHABLE_EDGES, dtype=np.byte)
	return BoardModel(cl, rows, cols)


@pytest.fixture
def deck_2x2():
	"""A 2x2 :class:`BoardModel` -- the smallest board that can hold a match."""
	return _board(2, 2)


@pytest.fixture
def deck_3x3():
	"""A 3x3 :class:`BoardModel`."""
	return _board(3, 3)


@pytest.fixture
def deck_full():
	"""A 5x5 :class:`BoardModel` -- the default game size (``--rows 5 --cols 5``)."""
	return _board(5, 5)


@pytest.fixture
def live_board_server():
	"""Spin up the real HTTP/SSE server on a free port and tear it down after.

	Yields ``(store, base_url, model)`` mirroring the webserver's own test
	fixture, so integration tests drive the genuine request/response surface.
	"""
	from pasyans.webserver import PairingStore, start_server

	store = PairingStore()
	store.open_session()  # open the gate: while closed every request is 423
	model = _board(2, 2)
	server = start_server(store, 0, model=model)
	port = server.server_address[1]
	try:
		yield store, f"http://127.0.0.1:{port}", model
	finally:
		server.shutdown()
		server.server_close()


@pytest.fixture
def approve(live_board_server):
	"""Return a helper that pairs + approves a session and hands back a bearer token.

	Usage::

	    def test_x(approve):
	        store, base, model = ...  # via live_board_server
	        token = approve(base)
	"""
	import json
	import urllib.request

	_store, base, _model = live_board_server

	def _approve(allow_edits=True, allow_play=True):
		req = urllib.request.Request(
			f"{base}/pair",
			method="POST",
			data=json.dumps({"name": "gina"}).encode(),
			headers={"Content-Type": "application/json"},
		)
		with urllib.request.urlopen(req, timeout=5) as resp:
			pair = json.loads(resp.read())
		token = pair["id"]  # the pairing id doubles as the bearer token
		body = json.dumps(
			{
				"id": token,
				"allow_edits": allow_edits,
				"allow_play": allow_play,
			}
		).encode()
		req = urllib.request.Request(
			f"{base}/operator/approve",
			method="POST",
			data=body,
			headers={"Content-Type": "application/json"},
		)
		with urllib.request.urlopen(req, timeout=5) as resp:
			resp.read()
		return token

	return _approve
