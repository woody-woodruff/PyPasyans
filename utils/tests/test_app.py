#!/usr/bin/env python3
"""utils/tests/test_app.py — unit tests for the Tk-thread pump.

Covers :class:`pasyans.app.AppController`: the ordering contract inside one
step (publish inbound browser clicks, then drain FIFO, then reconcile), the version guard
that keeps the local player's own moves from triggering a redundant full-grid repaint, and
the no-web-bridge path where there is nothing to publish. Rendering stays injected, so all
assertions are on recorded sink calls -- no GUI needed. :func:`pasyans.app.start_bridge` is
covered here too, with the HTTP server swapped for a recorder so no port is ever bound.
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
import time
import unittest
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image

from pasyans import app as app_module
from pasyans.app import (
	AppController,
	FaceStore,
	GameState,
	PreparedDeck,
	build_game_state,
	enable_web_bridge,
	format_dry_run_lines,
	resolve_backs,
	run_cli_mode,
	run_self_test,
	start_bridge,
)
from pasyans.backs import BackAssigner
from pasyans.cli import build_parser, parse_args
from pasyans.deck import DECK_SIZE, GRID_SIZE, WedgeCompositor
from pasyans.events import EventBus, LocalClick, RemoteClick, Reset
from pasyans.gui_data import find_defs_csv, load_card_defs, load_or_generate_card_list
from pasyans.model import BoardModel
from pasyans.webserver import PairingStore


def _card_list(edges: list) -> np.ndarray:
	# Same shape the production loader hands ``BoardModel``: a byte array of edge nibbles.
	return np.array(edges, dtype=np.byte)


def _model() -> BoardModel:
	"""A 2x2 board of plain cards; enough state for real click/reset mutations."""
	return BoardModel(_card_list([[1, 2, 3, 4]] * 4), 2, 2)


class _Recorder:
	"""Callable that appends its arguments, standing in for a Tk paint helper."""

	def __init__(self) -> None:
		self.calls: list = []

	def click(self, x: int, y: int) -> None:
		self.calls.append(("click", x, y))

	def reset(self) -> None:
		self.calls.append(("reset",))

	def paint(self) -> None:
		self.calls.append(("paint",))

	def names(self) -> list[str]:
		return [c[0] for c in self.calls]


class _FakeStore:
	"""Safe-keep stand-in handing out a fixed batch of browser clicks once."""

	def __init__(self, clicks: list[tuple[int, int]]) -> None:
		self._pending = list(clicks)
		self.taken = 0

	def take_clicks(self) -> list[tuple[int, int]]:
		self.taken += 1
		out, self._pending = self._pending, []
		return out


def _controller(
	model: BoardModel | None = None,
	*,
	store: _FakeStore | None = None,
	click_sink: Callable[[int, int], None] | None = None,
) -> tuple[AppController, _Recorder, EventBus, BoardModel]:
	rec = _Recorder()
	bus = EventBus()
	m = model if model is not None else _model()
	app = AppController(
		m,
		bus,
		click_sink=click_sink if click_sink is not None else rec.click,
		reset_sink=rec.reset,
		repaint_fn=rec.paint,
		pairing_store=store,
	)
	return app, rec, bus, m


class TestStepOrdering(unittest.TestCase):
	def test_applies_queued_browser_clicks(self):
		app, rec, _, _ = _controller(store=_FakeStore([(0, 0), (1, 1)]))
		result = app.step()
		self.assertEqual(rec.calls, [("click", 0, 0), ("click", 1, 1)])
		self.assertEqual(result.applied, 2)

	def test_pre_existing_bus_command_runs_before_a_published_click(self):
		# The store is drained onto the bus *before* dispatch, so anything already queued
		# (an operator reply, say) keeps its place ahead of an inbound browser click.
		app, rec, bus, _ = _controller(store=_FakeStore([(1, 1)]))
		bus.publish(LocalClick(x=0, y=0))
		app.step()
		self.assertEqual(rec.calls, [("click", 0, 0), ("click", 1, 1)])

	def test_reset_reaches_the_reset_sink(self):
		app, rec, bus, _ = _controller()
		bus.publish(Reset())
		app.step()
		self.assertEqual(rec.calls, [("reset",)])

	def test_no_store_publishes_nothing_but_still_drains(self):
		app, rec, bus, _ = _controller()  # pairing_store=None: headless run
		bus.publish(RemoteClick(token="", x=1, y=0))
		result = app.step()
		self.assertEqual(rec.calls, [("click", 1, 0)])
		self.assertFalse(result.repainted)

	def test_empty_step_is_quiet_and_does_not_touch_the_store(self):
		store = _FakeStore([])
		app, rec, _, _ = _controller(store=store)
		# A store hands out its batch once; publishing zero clicks must not even ask it.
		app.publish_queued_remote_clicks()
		self.assertEqual(store.taken, 1)
		before = store.taken
		result = app.step()
		self.assertEqual(before, 1)
		self.assertEqual(result, type(result)(applied=0, repainted=False))
		self.assertEqual(rec.names(), [])

	def test_multiple_steps_keep_fifo_order_across_passes(self):
		app, rec, bus, _ = _controller(store=_FakeStore([(0, 1)]))
		bus.publish(LocalClick(x=0, y=0))
		app.step()
		bus.publish(LocalClick(x=1, y=1))
		app.step()
		self.assertEqual(rec.calls, [("click", 0, 0), ("click", 0, 1), ("click", 1, 1)])


class TestVersionGuard(unittest.TestCase):
	def test_construction_alone_never_looks_like_a_remote_change(self):
		app, rec, _, _ = _controller()
		self.assertFalse(app.reconcile_remote())
		self.assertEqual(rec.names(), [])

	def test_out_of_band_mutation_repaints_once(self):
		app, rec, _, m = _controller()
		m.zero()  # another device moved; version bumps
		self.assertTrue(app.reconcile_remote())
		self.assertEqual(rec.names(), ["paint"])
		# Stamped by the reconcile itself, so a second look is a no-op.
		self.assertFalse(app.reconcile_remote())
		self.assertEqual(rec.names(), ["paint"])

	def test_stamp_version_suppresses_repaint_for_local_work(self):
		app, rec, _, m = _controller()
		m.deck[0] = 7
		app.stamp_version()  # Tk already painted this as part of its own handler
		self.assertFalse(app.reconcile_remote())
		self.assertEqual(rec.names(), [])

	def test_step_reports_repaint_only_when_the_version_moved(self):
		app, rec, _, m = _controller()
		self.assertFalse(app.step().repainted)
		m.zero()
		self.assertTrue(app.step().repainted)
		self.assertFalse(app.step().repainted)
		self.assertEqual(rec.names(), ["paint"])

	def test_reconcile_survives_a_full_reset(self):
		# ``reset`` mutates the model on this thread; stamping after it must leave the
		# guard consistent rather than permanently behind.
		app, _, _, m = _controller()
		m.reset()
		app.stamp_version()
		self.assertFalse(app.reconcile_remote())
		self.assertEqual(app.last_version, m.version)


class TestPublishQueuedRemoteClicks(unittest.TestCase):
	def test_returns_count_and_leaves_events_on_the_bus(self):
		store = _FakeStore([(0, 0), (1, 0), (0, 1)])
		app, _, bus, _ = _controller(store=store)
		self.assertEqual(app.publish_queued_remote_clicks(), 3)
		drained = bus.drain()
		self.assertEqual(len(drained), 3)
		self.assertEqual([(e.x, e.y) for e in drained if isinstance(e, RemoteClick)], [(0, 0), (1, 0), (0, 1)])

	def test_token_is_empty_by_contract(self):
		# ``token`` is reserved for the undo path; remote clicks carry none.
		app, _, bus, _ = _controller(store=_FakeStore([(0, 0)]))
		app.publish_queued_remote_clicks()
		event = bus.drain()[0]
		assert isinstance(event, RemoteClick)
		self.assertEqual(event.token, "")

	def test_without_a_store_returns_zero(self):
		app, _, _, _ = _controller()
		self.assertEqual(app.publish_queued_remote_clicks(), 0)


class TestSinksAreTheOnlyMutationPath(unittest.TestCase):
	def test_click_sink_mutating_the_model_does_not_double_paint(self):
		# Production wires click_sink to the canvas helper, which paints AND leaves the
		# model stamped elsewhere; here the sink mutates the model directly, which is the
		# case the guard exists for.
		m = _model()
		holder: list = []

		def sink(x: int, y: int) -> None:
			m.click(x, y)
			holder[0].stamp_version()

		app, rec, bus, _ = _controller(m, click_sink=sink)
		holder.append(app)
		bus.publish(LocalClick(x=0, y=0))
		result = app.step()
		self.assertEqual(result.applied, 1)
		self.assertFalse(result.repainted)
		self.assertEqual(rec.names(), [])

	def test_unstamped_sink_mutation_is_caught_by_the_guard(self):
		# Same mutation without stamping -- exactly what a second device looks like --
		# must be picked up on the next pass.
		m = _model()

		def sink(x: int, y: int) -> None:
			m.click(x, y)

		app, rec, bus, _ = _controller(m, click_sink=sink)
		bus.publish(LocalClick(x=0, y=0))
		result = app.step()
		self.assertTrue(result.repainted)
		self.assertEqual(rec.names(), ["paint"])

	def test_model_property_exposes_the_board(self):
		m = _model()
		app, _, _, _ = _controller(m)
		self.assertIs(app.model, m)


class TestStartBridge(unittest.TestCase):
	"""``start_bridge`` wiring, with the HTTP server replaced by a recorder."""

	def setUp(self):
		self.launches: list[tuple] = []

		def launch(store, port, **kwargs):
			self.launches.append((store, port, kwargs))
			return "server-handle"

		self.model = _model()
		self.card_defs = np.array([[1]])
		self.png = lambda x, y: None
		self.slot_images: dict[tuple[int, int], object] = {}
		self.assigner = BackAssigner([])
		self.paint = _Recorder()
		self.bridge = start_bridge(
			self.model,
			port=8123,
			session_ttl=60.0,
			card_defs=self.card_defs,
			card_png=self.png,
			slot_images=self.slot_images,
			card_size=80,
			back_assigner=self.assigner,
			click_sink=self.paint.click,
			reset_sink=self.paint.reset,
			repaint_fn=self.paint.paint,
			launch=launch,
		)

	def test_server_gets_the_store_that_the_bridge_hands_back(self):
		# The server queues clicks into the store; the controller drains that same store, so
		# a mismatch would silently drop every browser tap.
		self.assertEqual(len(self.launches), 1)
		store, port, kwargs = self.launches[0]
		self.assertIs(store, self.bridge.pairing_store)
		self.assertEqual(port, 8123)
		self.assertIs(kwargs["model"], self.model)
		self.assertIs(kwargs["card_defs"], self.card_defs)
		self.assertIs(kwargs["card_png"], self.png)
		self.assertIs(kwargs["slot_images"], self.slot_images)
		self.assertEqual(kwargs["card_size"], 80)
		self.assertIs(kwargs["back_assigner"], self.assigner)

	def test_session_starts_shut(self):
		# Starting the bridge serves the page, but nobody may act until the operator approves
		# them from the Friends dialog.
		self.assertFalse(self.bridge.pairing_store.can_play("someone"))
		self.assertFalse(self.bridge.pairing_store.can_edit("someone"))

	def test_controller_applies_clicks_published_on_the_returned_bus(self):
		self.bridge.bus.publish(RemoteClick(token="t", x=3, y=4))
		result = self.bridge.controller.step()
		self.assertEqual(result.applied, 1)
		self.assertEqual(self.paint.names(), ["click"])


# ---------------------------------------------------------------------------
# Pre-flight diagnostics -- moved out of main() so they run headless.


class DryRunLinesTests(unittest.TestCase):
	def test_no_plan_reports_placeholders(self) -> None:
		lines = format_dry_run_lines(None, 7)
		self.assertEqual(len(lines), 1)
		self.assertIn("no in-memory deck", lines[0])

	def test_plan_summary_and_face_rows(self) -> None:
		plan = [[1, 2, 3, 4], [-5, 6, -7, 8]]
		lines = format_dry_run_lines(plan, 3)
		self.assertIn("2 faces, 8 wedge slots, 8 distinct wedges   seed=3", lines[0])
		self.assertIn("wedge-once   : True", lines[1])
		self.assertIn("sibling-free : True", lines[2])
		self.assertEqual(lines[-1], "  face  1   T  -5  R  +6  B  -7  L  +8")


class SelfTestTests(unittest.TestCase):
	FIXTURES = Path(__file__).resolve().parents[2] / "LoremIpsoCards"

	def test_missing_state_fails_loudly(self) -> None:
		with contextlib.redirect_stdout(io.StringIO()) as buf:
			rc = run_self_test(plan=None, card_list=None, card_defs=None, deck_size=DECK_SIZE, grid_size=GRID_SIZE)
		self.assertGreater(rc, 0)
		self.assertIn("[FAIL] edge matrix", buf.getvalue())

	def test_full_deck_passes_every_check(self) -> None:
		compositor = WedgeCompositor(self.FIXTURES, 96, seed=1)
		card_list = load_or_generate_card_list(50, True, False, deck_size=DECK_SIZE)
		card_defs = load_card_defs(find_defs_csv(self.FIXTURES))
		with contextlib.redirect_stdout(io.StringIO()) as buf:
			rc = run_self_test(
				plan=compositor.plan,
				card_list=card_list,
				card_defs=card_defs,
				deck_size=DECK_SIZE,
				grid_size=GRID_SIZE,
			)
		self.assertEqual(rc, 0)
		self.assertIn("self-test:", buf.getvalue())


def _faces_with_one_revealed() -> FaceStore:
	"""A face store where card 1 has been revealed and nothing else has."""
	return FaceStore(3, _CountingCompositor(), initial=[None, Image.new("RGB", (4, 6)), None])


class TestEnableWebBridge(unittest.TestCase):
	"""``enable_web_bridge`` -- the ``--port`` gate and the face-store provider."""

	def setUp(self) -> None:
		self.model = _model()
		self.calls: list[tuple[tuple, dict]] = []

		def launch(*args, **kwargs):
			class _Server:
				port = 8123

				def set_controller(self, controller) -> None:
					pass

				def shutdown(self) -> None:
					pass

			self.calls.append((args, kwargs))
			return _Server()

		self.launch = launch

	def _enable(self, argv: list[str]):
		return enable_web_bridge(
			parse_args(build_parser(), argv),
			model=self.model,
			faces=_faces_with_one_revealed(),
			card_defs=None,
			slot_images=None,
			card_size=70,
			back_assigner=None,
			click_sink=lambda x, y: None,
			reset_sink=lambda: None,
			repaint_fn=lambda: None,
			launch=self.launch,
		)

	def test_no_port_means_no_server_and_no_launch_call(self):
		self.assertIsNone(self._enable([]))
		self.assertEqual(self.calls, [])

	def test_port_starts_the_server_with_the_same_arguments_as_before(self):
		bridge = self._enable(["--port", "8123", "--session-ttl", "90"])

		self.assertIsNotNone(bridge)
		self.assertEqual(len(self.calls), 1)
		args, kwargs = self.calls[0]
		# ``start_server`` is called positionally with the pairing store and port,
		# and by keyword with everything the routes need.
		self.assertEqual(args, (bridge.pairing_store, 8123))
		self.assertIs(kwargs["model"], self.model)
		# ``session_ttl`` is spent inside ``start_bridge`` (it configures the pairing
		# store), so what reaches the server is the board plus its renderers.
		self.assertEqual(
			sorted(kwargs),
			["back_assigner", "card_defs", "card_png", "card_size", "model", "slot_images"],
		)
		self.assertEqual(kwargs["card_size"], 70)
		self.assertIsNone(kwargs["slot_images"])
		self.assertIs(kwargs["back_assigner"], None)

	def test_bridge_hands_back_what_run_stores_globally(self):
		bridge = self._enable(["--port", "8123"])

		assert bridge is not None
		self.assertIsInstance(bridge.controller, AppController)
		self.assertIsInstance(bridge.pairing_store, PairingStore)
		self.assertEqual(bridge.server.port, 8123)

	def test_card_png_provider_is_built_from_the_face_store(self):
		bridge = self._enable(["--port", "8123"])

		assert bridge is not None
		png = self.calls[0][1]["card_png"]
		self.assertIsNotNone(png)
		assert png is not None
		self.assertTrue(png(1).startswith(b"\x89PNG"))  # revealed face -> PNG bytes
		self.assertIsNone(png(2))  # never revealed -> the route answers 404


class _CountingCompositor:
	"""Minimal stand-in that records which faces :class:`FaceStore` asks for."""

	def __init__(self) -> None:
		self.calls: list[int] = []

	def generate_face(self, card: int):
		self.calls.append(card)
		return f"face-{card}"


class TestBuildGameState(unittest.TestCase):
	"""``build_game_state`` -- the board, its face store and the worker that fills it."""

	def setUp(self) -> None:
		self.card_list = np.array([1, 2, 3, 4, 5, 6], dtype=np.int32)
		self.compositor = _CountingCompositor()

	def test_builds_the_three_objects_for_the_requested_layout(self):
		state = build_game_state(self.card_list, 2, 3, {(0, 0)}, self.compositor)

		self.assertIsInstance(state, GameState)
		self.assertEqual(state.model.spread.shape, (3, 2))  # model indexes spread[x, y]
		self.assertEqual(state.model.deck_size, len(self.card_list))
		self.assertEqual(state.model.void_cells, {(0, 0)})
		self.assertEqual(state.faces.deck_size, len(self.card_list))

	def test_nothing_is_composed_at_build_time(self):
		# Every face stays lazy so no click ever waits on PIL; the pump paints what lands.
		state = build_game_state(self.card_list, 2, 3, set(), self.compositor)

		self.assertIsNone(state.faces.get(0))
		self.assertEqual(self.compositor.calls, [])

	def test_worker_fills_the_same_store_it_was_built_with(self):
		# The pump reads store and worker as a pair, so they must not be two stores.
		state = build_game_state(self.card_list, 2, 3, set(), self.compositor)
		state.worker.request(0)

		face = None
		for _ in range(100):
			face = state.faces.get(0)
			if face is not None:
				break
			time.sleep(0.02)

		self.assertEqual(face, "face-0")
		self.assertEqual(self.compositor.calls, [0])
		# No teardown of the worker: like the app itself it is a daemon parked on its queue.


if __name__ == "__main__":
	unittest.main()


class TestResolveBacks:
	def _args(self, tmp_path, monkeypatch, argv):
		# Hermetic: parse_args reads ./pasyans.toml from the working directory.
		monkeypatch.chdir(tmp_path)
		return parse_args(build_parser(), argv)

	def test_default_mode_is_the_procedural_pattern(self, tmp_path, monkeypatch):
		setup = resolve_backs(self._args(tmp_path, monkeypatch, []), 80)
		assert setup.mode == "pattern"

	def test_packaged_web_dir_is_searched_without_any_source_flag(self, tmp_path, monkeypatch):
		root = tmp_path / "web" / "backs"
		root.mkdir(parents=True)
		Image.new("RGB", (64, 90), (30, 30, 200)).save(root / "a.png")
		args = self._args(tmp_path, monkeypatch, ["--card-backs", "sources"])
		setup = resolve_backs(args, 80, web_dir=tmp_path / "web")
		assert setup.mode == "sources"
		assert len(setup.assigner) >= 1

	def test_explicit_seed_beats_deal_seed(self, tmp_path, monkeypatch):
		args = self._args(tmp_path, monkeypatch, ["--seed", "5", "--back-seed", "77"])
		assert resolve_backs(args, 80).seed == 77

	def test_deal_seed_carries_to_the_backs_when_no_back_seed(self, tmp_path, monkeypatch):
		args = self._args(tmp_path, monkeypatch, ["--seed", "5"])
		assert resolve_backs(args, 80).seed == 5

	def test_drawn_seed_stays_in_range_and_repeats_for_a_given_slot(self, tmp_path, monkeypatch):
		setup = resolve_backs(self._args(tmp_path, monkeypatch, []), 80)
		assert 0 <= setup.seed < (1 << 30)
		first = resolve_backs(self._args(tmp_path, monkeypatch, ["--back-seed", "9"]), 80)
		second = resolve_backs(self._args(tmp_path, monkeypatch, ["--back-seed", "9"]), 80)
		# Same seed means the same slot picks the same art; compare which entry each one landed on.
		a = first.assigner
		b = second.assigner
		assert a.assets.index(a.assign(3, 4)) == b.assets.index(b.assign(3, 4))


class TestRunCliMode:
	"""The print-and-exit modes resolve before a window exists, so each returns its status."""

	def _args(self, tmp_path, monkeypatch, argv):
		# chdir into tmp_path so a real pasyans.toml beside the sources cannot leak in
		monkeypatch.chdir(tmp_path)
		return parse_args(build_parser(), ["--seed", "7", *argv])

	def _deck(self, **overrides):
		"""A prepared board that needs no files; each test replaces what its mode reads."""
		deck = PreparedDeck(
			grid_rows=5,
			grid_cols=5,
			deck_size=DECK_SIZE,
			void_cells=set(),
			slot_images={},
			sources_dir=None,
			card_size=100,
			mat_border=4,
			card_list=np.zeros(DECK_SIZE, dtype=int),
			card_defs=None,
			compositor=object(),
			plan=None,
		)
		return dataclasses.replace(deck, **overrides)

	def _stub(self, monkeypatch, name, result):
		"""Swap one mode helper for a recorder, the way the rest of this file swaps collaborators."""
		calls = []

		def _fake(*args, **kwargs):
			calls.append((args, kwargs))
			return result

		monkeypatch.setattr(app_module, name, _fake)
		return calls

	def test_no_mode_requested_returns_none_and_prints_nothing(self, tmp_path, monkeypatch, capsys):
		assert run_cli_mode(self._args(tmp_path, monkeypatch, []), self._deck()) is None
		captured = capsys.readouterr()
		assert captured.out == ""
		assert captured.err == ""

	def test_dry_run_reports_the_plan_and_exits_zero(self, tmp_path, monkeypatch, capsys):
		code = run_cli_mode(self._args(tmp_path, monkeypatch, ["--dry-run"]), self._deck())
		out = capsys.readouterr().out
		assert code == 0
		assert "no in-memory deck (--sources not given)" in out

	def test_self_test_status_is_returned_rather_than_raised(self, tmp_path, monkeypatch):
		"""A clean self-test reports zero problems; any problem is a failed status."""
		deck = self._deck(card_list=np.ones(DECK_SIZE, dtype=int))
		args = self._args(tmp_path, monkeypatch, ["--self-test"])
		calls = self._stub(monkeypatch, "run_self_test", 0)
		assert run_cli_mode(args, deck) == 0
		self._stub(monkeypatch, "run_self_test", 2)
		assert run_cli_mode(args, deck) == 1
		(_args, kwargs) = calls[0]
		assert kwargs["card_list"] is deck.card_list
		assert kwargs["card_defs"] is deck.card_defs
		assert kwargs["deck_size"] == DECK_SIZE
		# The constant, not rows*cols: --self-test checks the default board it was written for.
		assert kwargs["grid_size"] == GRID_SIZE

	def test_list_sources_without_a_source_dir_is_a_usage_error(self, tmp_path, monkeypatch, capsys):
		code = run_cli_mode(self._args(tmp_path, monkeypatch, ["--list-sources"]), self._deck())
		captured = capsys.readouterr()
		assert code == 2
		assert captured.out == ""
		assert captured.err == "--list-sources needs --sources <dir>\n"

	def test_list_sources_prints_the_inventory_for_the_given_directory(self, tmp_path, monkeypatch, capsys):
		src = tmp_path / "cards"
		args = self._args(tmp_path, monkeypatch, ["--sources", str(src), "--list-sources"])
		calls = self._stub(monkeypatch, "format_source_inventory_lines", ["01.png  ok", "02.png  skipped"])
		code = run_cli_mode(args, self._deck(sources_dir=src, deck_size=20))
		assert code == 0
		assert capsys.readouterr().out == "01.png  ok\n02.png  skipped\n"
		(positional, _kwargs) = calls[0]
		# Handed straight through: argparse already made it a Path, so re-wrapping would only hide drift.
		assert positional[0] is args.source_images
		assert positional[1] == 20

	def test_dump_cards_without_a_deck_is_a_usage_error(self, tmp_path, monkeypatch, capsys):
		args = self._args(tmp_path, monkeypatch, ["--dump-cards", str(tmp_path / "faces")])
		assert run_cli_mode(args, self._deck()) == 2
		captured = capsys.readouterr()
		assert captured.out == ""
		assert captured.err == "--dump-cards needs --sources <dir> so a deck exists in memory\n"

	def test_dump_cards_composites_the_prepared_deck_into_the_given_directory(self, tmp_path, monkeypatch, capsys):
		out_dir = tmp_path / "faces"
		args = self._args(tmp_path, monkeypatch, ["--dump-cards", str(out_dir)])
		deck = self._deck(plan=object())
		calls = self._stub(monkeypatch, "dump_card_faces", "wrote 20 faces")
		assert run_cli_mode(args, deck) == 0
		assert capsys.readouterr().out == "wrote 20 faces\n"
		(_positional, kwargs) = calls[0]
		assert kwargs["compositor"] is deck.compositor
		assert kwargs["out"] is args.dump_cards
		assert kwargs["grid_size"] == GRID_SIZE


class _FakeRoot:
	"""Stands in for Tk's scheduler: prepare_board_art only hands it to the animation."""

	def __init__(self) -> None:
		self.scheduled: list[tuple[int, object]] = []

	def after(self, delay_ms: int, fn) -> None:
		self.scheduled.append((delay_ms, fn))


class _FakeAssigner:
	"""Stands in for a BackAssigner: prepare_board_art only counts it and hands it on."""

	def __len__(self) -> int:
		return 3


class TestPrepareBoardArt:
	def _run(self, monkeypatch, **overrides):
		import pasyans.app as app

		order: list[str] = []
		calls: dict[str, dict] = {}
		assigner = _FakeAssigner()
		pimages = ["slot-image"]
		overlay = object()

		def fake_resolve(args, card_size, **kwargs):
			order.append("resolve")
			calls["resolve"] = {"args": args, "card_size": card_size}
			return app.BackSetup(mode="sources", seed=1234, assigner=assigner)

		def fake_base(**kwargs):
			order.append("base")
			calls["base"] = kwargs
			return pimages, overlay

		def fake_anim(**kwargs):
			order.append("animate")
			calls["animate"] = kwargs

		monkeypatch.setattr(app, "resolve_backs", fake_resolve)
		monkeypatch.setattr(app, "build_base_images", fake_base)
		monkeypatch.setattr(app, "start_back_animation", fake_anim)
		root = _FakeRoot()
		kwargs = dict(
			root=root,
			slot_images={(0, 0): "/tmp/a.png"},
			card_size=80,
			rows=6,
			cols=5,
			showing_back=lambda x, y: True,
		)
		kwargs.update(overrides)
		art = app.prepare_board_art(object(), **kwargs)
		return art, order, calls, root, assigner, pimages, overlay

	def test_the_three_steps_run_in_order(self, monkeypatch):
		# Compositing before resolving is impossible, and animating before compositing
		# would repaint slots still under the loading overlay -- see the wrapper's docstring.
		_, order, _, _, _, _, _ = self._run(monkeypatch)
		assert order == ["resolve", "base", "animate"]

	def test_returns_what_the_board_paints_from(self, monkeypatch):
		art, _, _, _, assigner, pimages, overlay = self._run(monkeypatch)
		assert art.pimages is pimages
		assert art.assigner is assigner
		assert art.overlay is overlay

	def test_composition_sees_the_slots_and_the_resolved_assigner(self, monkeypatch):
		_, _, calls, _, assigner, _, _ = self._run(monkeypatch)
		assert calls["base"]["back_assigner"] is assigner
		assert calls["base"]["size"] == 80
		assert calls["base"]["rows"] == 6
		assert calls["base"]["cols"] == 5

	def test_animation_gets_the_scheduler_and_those_same_images(self, monkeypatch):
		_, _, calls, root, assigner, pimages, _ = self._run(monkeypatch)
		assert calls["animate"]["root"] is root
		assert calls["animate"]["pimages"] is pimages
		assert calls["animate"]["back_assigner"] is assigner
		assert calls["animate"]["size"] == 80

	def test_eligibility_is_passed_through_unwrapped(self, monkeypatch):
		# The predicate has to stay the caller's: only it knows which slots are face-down.
		sentinel = lambda x, y: False  # noqa: E731
		_, _, calls, _, _, _, _ = self._run(monkeypatch, showing_back=sentinel)
		assert calls["animate"]["showing_back"] is sentinel

	def test_the_resolution_line_reaches_stderr_once(self, monkeypatch, capsys):
		self._run(monkeypatch)
		err = capsys.readouterr().err
		assert err.count("[gui] card backs:") == 1
		assert "sources" in err and "seed=1234" in err
