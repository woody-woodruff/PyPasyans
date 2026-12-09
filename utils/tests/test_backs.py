"""Tests for the decoupled GUI card-back seam (pasyans/backs.py)."""

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root

import numpy as np
import pytest
from PIL import Image

from pasyans import backs as B
from pasyans import cli as C
from pasyans.imageio import readable


def _png_bytes(color=(10, 20, 30), size=(64, 64)):
	buf = io.BytesIO()
	Image.new("RGB", size, color).save(buf, format="PNG")
	return buf.getvalue()


def _gif_bytes(frames=((255, 0, 0), (0, 0, 255)), durations=(80, 120), size=(40, 40)):
	imgs = [Image.new("P", size) for _ in frames]
	for im, c in zip(imgs, frames):
		im.putpalette([c[0], c[1], c[2]] * 256)
	buf = io.BytesIO()
	imgs[0].save(buf, format="GIF", save_all=True, append_images=imgs[1:], duration=list(durations), loop=0)
	return buf.getvalue()


class TestProcedural:
	def test_deterministic(self):
		a = np.asarray(B.draw_procedural_back(120))
		b = np.asarray(B.draw_procedural_back(120))
		assert np.array_equal(a, b)

	def test_matches_deck_generate_back(self):
		from pasyans.deck import WedgeCompositor

		deck_back = WedgeCompositor("LoremIpsoCards", 440, seed=1).generate_back()
		ref = B.draw_procedural_back(440, (15, 10, 30))
		assert np.array_equal(np.asarray(deck_back), np.asarray(ref))

	def test_asset_is_static_png(self):
		a = B.BackAsset.procedural(sz=96)
		assert a.kind == "static" and a.mime == "image/png"
		assert len(a.frames) == 1 and a.raw[:8] == b"\x89PNG\r\n\x1a\n"


class TestFromFile:
	def test_static_png(self, tmp_path):
		p = tmp_path / "b.png"
		p.write_bytes(_png_bytes())
		a = B.BackAsset.from_file(p)
		assert a.kind == "static" and a.mime == "image/png" and len(a.frames) == 1

	def test_animated_gif_keeps_frames_and_raw(self, tmp_path):
		p = tmp_path / "anim.gif"
		raw = _gif_bytes()
		p.write_bytes(raw)
		a = B.BackAsset.from_file(p)
		assert a.kind == "animated" and a.mime == "image/gif"
		assert len(a.frames) >= 2 and len(a.durations) == len(a.frames)
		assert a.raw == raw  # original bytes preserved for browser passthrough


class TestDiscovery:
	def test_finds_only_images_under_backs(self, tmp_path):
		root = tmp_path / "imgdir"
		(root / "backs").mkdir(parents=True)
		(root / "backs" / "one.png").write_bytes(_png_bytes((1, 2, 3)))
		(root / "backs" / "two.gif").write_bytes(_gif_bytes())
		(root / "backs" / "notes.txt").write_text("ignore me")
		found = B.discover_back_paths([root])
		names = sorted(p.name for p in found)
		assert names == ["one.png", "two.gif"]

	def test_missing_dir_is_empty(self, tmp_path):
		assert B.discover_back_paths([tmp_path / "nope"]) == []

	def test_dedup_across_roots(self, tmp_path):
		root = tmp_path / "r"
		(root / "backs").mkdir(parents=True)
		(root / "backs" / "only.png").write_bytes(_png_bytes())
		assert len(B.discover_back_paths([root, root])) == 1


class TestBuildAssets:
	def test_gifs_mode_uses_bundled_defaults(self):
		assets = B.build_assets(mode="gifs")
		assert len(assets) == len(B.DEFAULT_BACK_NAMES)

	def test_fallback_to_procedural(self, monkeypatch):
		monkeypatch.setattr(B, "default_back_paths", lambda: [])
		assets = B.build_assets(mode="gifs")
		assert len(assets) == 1 and assets[0].kind == "static"

	def test_extra_dirs_used(self, tmp_path):
		d = tmp_path / "explicit"
		d.mkdir()
		(d / "x.png").write_bytes(_png_bytes((5, 5, 5)))
		assets = B.build_assets(mode="sources", roots=[], extra_dirs=[d])
		assert len(assets) == 1 and assets[0].mime == "image/png"


class TestAssigner:
	def test_single_asset_stable_everywhere(self):
		a = B.BackAssigner([B.BackAsset.procedural()], seed=1)
		assert all(a.assign(x, y) is a.assets[0] for x in range(4) for y in range(4))

	def test_multi_deterministic_per_coord(self):
		multi = [B.BackAsset.procedural() for _ in range(4)]
		asg = B.BackAssigner(multi, seed=7)
		assert asg.assign(2, 3) is asg.assign(2, 3)

	def test_multi_varies_across_slots(self):
		multi = [B.BackAsset.procedural() for _ in range(4)]
		asg = B.BackAssigner(multi, seed=7)
		picks = {id(asg.assign(x, y)) for x in range(8) for y in range(8)}
		assert len(picks) > 1

	def test_seed_changes_mapping(self):
		multi = [B.BackAsset.procedural() for _ in range(4)]
		a1 = B.BackAssigner(multi, seed=1)
		a2 = B.BackAssigner(multi, seed=2)
		diff = sum(a1.assign(x, y) is not a2.assign(x, y) for x in range(8) for y in range(8))
		assert diff > 0


class TestBundledDefaults:
	def test_default_files_exist(self):
		paths = B.default_back_paths()
		assert [p.name for p in paths] == list(B.DEFAULT_BACK_NAMES)
		assert all(p.is_file() for p in paths), "bundled backs must ship with the package"

	def test_default_dir_is_packaged_web_dir(self):
		assert B.default_back_dir().name == "web"
		assert B.default_back_dir().parent.name == "pasyans"

	def test_no_config_uses_bundled_defaults(self):
		assets = B.build_assets(mode="gifs", sz=96)
		assert len(assets) == len(B.DEFAULT_BACK_NAMES)
		assert all(a.kind == "animated" for a in assets)

	def test_explicit_sources_suppress_defaults(self, tmp_path):
		(tmp_path / "mine.png").write_bytes(_png_bytes())
		assets = B.build_assets(mode="sources", extra_dirs=[tmp_path], sz=96)
		assert len(assets) == 1 and assets[0].kind == "static"

	def test_unreadable_defaults_still_fall_back_to_procedural(self, monkeypatch):
		monkeypatch.setattr(B, "default_back_paths", lambda: [])
		monkeypatch.setattr(B, "discover_back_paths", lambda roots: [])
		assets = B.build_assets(mode="gifs", sz=96)
		assert len(assets) == 1 and assets[0].kind == "static"


class TestPatternMode:
	"""The default mode ignores every image source -- see also :func:`resolve_back_mode`."""

	def test_build_assets_returns_only_procedural(self, tmp_path):
		(tmp_path / "mine.gif").write_bytes(_gif_bytes())
		assets = B.build_assets(extra_dirs=[tmp_path], sz=96, mode="pattern")
		assert len(assets) == 1 and assets[0].kind == "static"

	def test_assigner_pool_single_asset(self, tmp_path):
		for i in range(2):
			(tmp_path / f"b{i}.png").write_bytes(_png_bytes(color=(i * 40, 10, 10)))
		on = B.build_back_assigner(mode="sources", extra_dirs=[tmp_path], seed=3, sz=96)
		off = B.build_back_assigner(mode="pattern", extra_dirs=[tmp_path], seed=3, sz=96)
		assert len(on.assets) == 2
		assert len(off.assets) == 1 and off.assets[0].kind == "static"

	def test_every_slot_gets_the_same_procedural_asset(self):
		asg = B.build_back_assigner(mode="pattern", seed=5, sz=96)
		picks = {id(asg.assign(r, c)) for r in range(3) for c in range(8)}
		assert len(picks) == 1


class TestBackModes:
	"""``--card-backs`` picks the source; pattern is the default, gifs are opt-in."""

	def test_default_is_pattern_only(self, tmp_path):
		(tmp_path / "mine.png").write_bytes(_png_bytes())
		assets = B.build_assets(extra_dirs=[tmp_path])
		assert len(assets) == 1 and assets[0].kind == "static"

	def test_gifs_mode_ignores_user_art(self, tmp_path):
		(tmp_path / "mine.png").write_bytes(_png_bytes())
		assets = B.build_assets(mode="gifs", extra_dirs=[tmp_path])
		assert [a.mime for a in assets] == ["image/gif"] * len(B.DEFAULT_BACK_NAMES)

	def test_unknown_mode_raises(self):
		import pytest

		with pytest.raises(ValueError):
			B.build_assets(mode="plaid")


class TestResolveBackMode:
	def _args(self, **kw):
		import argparse

		return argparse.Namespace(**{"card_backs": None, "no_card_back_images": False, **kw})

	def test_unset_is_pattern(self):
		assert C.resolve_back_mode(self._args()) == "pattern"

	def test_legacy_flag_means_pattern(self):
		assert C.resolve_back_mode(self._args(no_card_back_images=True)) == "pattern"

	def test_random_is_sources(self):
		assert C.resolve_back_mode(self._args(card_backs="random")) == "sources"

	def test_explicit_beats_legacy_flag(self):
		arg = self._args(card_backs="gifs", no_card_back_images=True)
		assert C.resolve_back_mode(arg) == "gifs"


class TestUnreadableFiles:
	"""A file we cannot decode must be skipped, never abort the launch.

	PIL raises whatever it likes for damaged input -- ``OSError``/``UnidentifiedImageError``
	for garbage, but also ``ValueError`` ("buffer is not large enough") and ``IndexError``
	when a header identifies a format whose body is missing or truncated.  Discovery used to
	catch only the first family, which turned one bad file in a back directory into a crash at
	startup.  These tests therefore assert *behaviour*, not exception classes.
	"""

	def _junk(self, tmp_path, name="broken.png"):
		p = tmp_path / name
		p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)  # magic that leads nowhere
		return p

	def test_discovery_skips_a_file_that_is_not_really_an_image(self, tmp_path):
		backdir = tmp_path / "backs"
		backdir.mkdir()
		(backdir / "good.png").write_bytes(_png_bytes())
		(backdir / "junk.png").write_bytes(b"\x89PNG\r\n\x1a\nnot an image at all")
		found = B.discover_back_paths([tmp_path])
		assert [p.name for p in found] == ["good.png"]

	def test_extra_dirs_survive_an_unreadable_file(self, tmp_path):
		(tmp_path / "ok.png").write_bytes(_png_bytes())
		self._junk(tmp_path)
		assets = B.build_assets(extra_dirs=[tmp_path], mode="sources")
		assert len(assets) == 1

	def test_gifs_mode_survives_an_unreadable_file(self, tmp_path):
		self._junk(tmp_path, name="broken.gif")
		assets = B.build_assets(extra_dirs=[tmp_path], mode="gifs")
		# The junk offers no animation, so it contributes nothing -- but it must not take the
		# whole run down with it.  Whatever remains (bundled defaults here) has to be decodable.
		assert assets and all(a.frames for a in assets)

	def test_is_animated_answers_no_instead_of_raising(self, tmp_path):
		assert B._is_animated(self._junk(tmp_path, name="broken.gif")) is False

	def test_packaged_favicon_is_reported_unusable(self):
		"""The shipped ``favicon.ico`` is exactly the malformed case above.

		It has a valid ICO header and too little data behind it, so PIL identifies it and then
		raises ``ValueError`` -- the path the old narrow except missed.  If PIL ever learns to
		decode it, this assertion fails on purpose: update the fixture rather than deleting it.
		"""
		fav = B.default_back_dir() / "favicon.ico"
		if not fav.is_file():
			pytest.skip(f"{fav} is not shipped in this checkout")
		assert readable(fav) is False
		assets = B.build_assets(extra_dirs=[fav.parent], mode="sources")
		assert all(a.frames for a in assets)


def _animated_asset(n_frames, durations):
	"""An in-memory animation, so the clock can be tested without a file or a timer."""
	return B.BackAsset(
		kind="animated",
		mime="image/gif",
		raw=b"",
		frames=[Image.new("RGB", (4, 4)) for _ in range(n_frames)],
		durations=list(durations),
	)


class TestAnimationClock:
	"""Which frame shows at a given moment -- pure arithmetic, no Tk timer involved."""

	def test_still_answers_zero_however_long_the_clock_runs(self):
		still = B.BackAsset.procedural()
		assert B.frame_index_at(still, 0) == 0
		assert B.frame_index_at(still, 10_000_000) == 0

	def test_each_frame_shows_for_its_own_duration(self, tmp_path):
		p = tmp_path / "anim.gif"
		p.write_bytes(_gif_bytes(durations=(80, 120)))
		asset = B.BackAsset.from_file(p)
		assert B.total_duration_ms(asset) == 200
		assert B.frame_index_at(asset, 0) == 0
		assert B.frame_index_at(asset, 79) == 0  # last instant of frame 0
		assert B.frame_index_at(asset, 80) == 1  # frame 1 starts exactly on its time
		assert B.frame_index_at(asset, 199) == 1

	def test_time_past_the_end_folds_back_instead_of_freezing(self, tmp_path):
		p = tmp_path / "anim.gif"
		p.write_bytes(_gif_bytes(durations=(80, 120)))
		asset = B.BackAsset.from_file(p)
		assert B.frame_index_at(asset, 200) == 0  # one whole turn later, back to the start
		assert B.frame_index_at(asset, 279) == 0  # ... and still cycling, not parked
		assert B.frame_index_at(asset, 280) == 1

	def test_a_still_never_schedules_a_tick(self, tmp_path):
		"""total_duration_ms == 0 is how the GUI is told 'do not arm a timer for this'."""
		static_png = tmp_path / "b.png"
		static_png.write_bytes(_png_bytes())
		assert B.total_duration_ms(B.BackAsset.from_file(static_png)) == 0

	def test_hand_built_asset_with_too_few_timings_still_draws(self):
		"""Frames and timings can disagree when an asset is assembled by hand."""
		asset = _animated_asset(3, [50])
		durations = B.frame_durations_ms(asset)
		assert len(durations) == 3  # one timing per frame, whatever the asset claimed
		assert B.frame_index_at(asset, sum(durations) - 1) == 2

	def test_a_zero_duration_frame_is_still_showable(self):
		"""A frame claiming no time would otherwise be skipped by a timer asked to wait 0 ms."""
		asset = _animated_asset(2, [0, 0])
		assert all(d > 0 for d in B.frame_durations_ms(asset))
		assert B.total_duration_ms(asset) > 0

	def test_the_wait_until_the_next_change_follows_each_frame_length(self):
		"""Uneven frames must wake the timer unevenly; a fixed cadence would drop or repeat frames."""
		asset = _animated_asset(2, [80, 120])
		assert B.next_frame_delay_ms(asset, 0) == 80  # first frame holds for its own length
		assert B.next_frame_delay_ms(asset, 30) == 50  # partway through, only what is left counts
		assert B.next_frame_delay_ms(asset, 90) == 110  # second frame runs from 80 to 200 ms

	def test_the_wait_wraps_at_the_end_of_a_cycle(self):
		asset = _animated_asset(2, [80, 120])
		assert B.next_frame_delay_ms(asset, 200) == 80  # folded back to the start of the loop
		assert B.next_frame_delay_ms(asset, 199) == 1  # never zero, which would spin a timer

	def test_a_still_has_nothing_to_wait_for(self):
		assert B.next_frame_delay_ms(B.BackAsset.procedural(), 0) == 0

	def test_sized_frames_are_opaque_and_remembered_per_size(self):
		"""The board pastes these straight into a slot, so they need finished pixels and no re-work."""
		asset = _animated_asset(2, [40, 60])
		frames = asset.sized_frames(16)
		assert [f.size for f in frames] == [(16, 16), (16, 16)]
		assert all(f.mode == "RGB" for f in frames)  # RGBA would blend against whatever was underneath
		assert asset.sized_frames(16) is frames  # same artwork, many slots: built once
		assert asset.sized_frames(32)[0].size == (32, 32)  # each size kept separately

	def test_sized_frames_survive_two_assets_that_share_empty_bytes(self):
		"""Caching keyed on the original bytes would confuse hand-built assets carrying none."""
		warm = B.BackAsset(kind="animated", mime="image/gif", raw=b"", frames=[Image.new("RGB", (4, 4), (255, 0, 0))], durations=[100])
		cool = B.BackAsset(kind="animated", mime="image/gif", raw=b"", frames=[Image.new("RGB", (4, 4), (0, 0, 255))], durations=[100])
		assert warm.sized_frames(4)[0].getpixel((2, 2)) == (255, 0, 0)
		assert cool.sized_frames(4)[0].getpixel((2, 2)) == (0, 0, 255)
