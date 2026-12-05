"""
utils.tests.test_cli_overlays -- tests for the CLI overlay resolvers.

Covers :func:`pasyans.cli.resolve_void_pairs` and
:func:`pasyans.cli.resolve_slot_images`: the coordinate rules behind ``--void``,
``--void-file`` and ``--slot-img-file``.  Headless; slot image paths are stub
files because the resolver checks existence, not decodability.
"""

from __future__ import annotations

import pathlib

import pytest
from PIL import Image

from pasyans import backs
from pasyans.cli import (
	build_parser,
	default_void_slot_images,
	parse_args,
	resolve_slot_images,
	resolve_void_pairs,
)


class TestResolveVoidPairs:
	def test_col_row_pairs_become_xy_cells(self):
		got = resolve_void_pairs([[0, 0], [13, 7]], rows=8, cols=14)
		assert got == {(0, 0), (13, 7)}

	def test_empty_input_is_valid(self):
		assert resolve_void_pairs([], rows=8, cols=14) == set()

	def test_negative_indices_count_from_the_bottom_right(self):
		assert resolve_void_pairs([[-1, -1]], rows=8, cols=14) == {(13, 7)}

	def test_duplicates_collapse(self):
		assert resolve_void_pairs([[2, 3], [2, 3]], rows=8, cols=14) == {(2, 3)}

	def test_out_of_range_names_the_pair(self):
		with pytest.raises(ValueError, match=r"void cell \[99, 99\] lies outside the grid"):
			resolve_void_pairs([[99, 99]], rows=8, cols=14)

	def test_still_out_of_range_after_wrapping(self):
		with pytest.raises(ValueError, match=r"void cell \[-15, 0\] lies outside the grid"):
			resolve_void_pairs([[-15, 0]], rows=8, cols=14)

	def test_bounds_follow_the_given_grid(self):
		with pytest.raises(ValueError, match=r"void cell \[4, 4\] lies outside the grid"):
			resolve_void_pairs([[4, 4]], rows=4, cols=4)

	def test_malformed_pair_raises(self):
		with pytest.raises(ValueError):
			resolve_void_pairs([[0]], rows=8, cols=14)

	def test_non_numeric_entries_raise(self):
		with pytest.raises(ValueError):
			resolve_void_pairs([["a", "b"]], rows=8, cols=14)


class TestResolveSlotImages:
	def _img(self, tmp_path, name="a.png"):
		path = tmp_path / name
		path.write_bytes(b"\x89PNG\r\n\x1a\n")
		return path

	def test_col_row_path_entries_become_xy_keys(self, tmp_path):
		img = self._img(tmp_path)
		got = resolve_slot_images([[3, 5, str(img)]], rows=8, cols=14)
		assert got == {(3, 5): pathlib.Path(str(img))}

	def test_multiple_slots_collected(self, tmp_path):
		a = self._img(tmp_path, "a.png")
		b = self._img(tmp_path, "b.gif")
		got = resolve_slot_images([[0, 0, str(a)], [1, 1, str(b)]], rows=8, cols=14)
		assert sorted(got) == [(0, 0), (1, 1)]

	def test_null_path_clears_the_slot(self, tmp_path):
		assert resolve_slot_images([[0, 0, None]], rows=8, cols=14) == {}

	def test_empty_input_is_valid(self):
		assert resolve_slot_images([], rows=8, cols=14) == {}

	def test_negative_indices_count_from_the_bottom_right(self, tmp_path):
		img = self._img(tmp_path)
		got = resolve_slot_images([[-1, -1, str(img)]], rows=8, cols=14)
		assert got == {(13, 7): pathlib.Path(str(img))}

	def test_short_entry_rejected(self, tmp_path):
		img = self._img(tmp_path)
		with pytest.raises(TypeError, match=r"slot entry .* is not \[col, row, imgpath\]"):
			resolve_slot_images([[0, str(img)]], rows=8, cols=14)

	def test_missing_file_named_in_error(self, tmp_path):
		missing = tmp_path / "gone.png"
		with pytest.raises(ValueError, match=r"slot image .* not found"):
			resolve_slot_images([[0, 0, str(missing)]], rows=8, cols=14)

	def test_off_grid_slot_rejected(self, tmp_path):
		img = self._img(tmp_path)
		with pytest.raises(ValueError, match=r"slot \[14, 0\] lies outside the grid"):
			resolve_slot_images([[14, 0, str(img)]], rows=8, cols=14)


class TestNoCardBackImagesFlag:
	"""``--no-card-back-images`` parses, defaults off, and is config-overridable."""

	def _parse(self, tmp_path, monkeypatch, argv):
		# Hermetic: no stray ./pasyans.toml from the repo root.
		monkeypatch.chdir(tmp_path)
		return parse_args(build_parser(), argv)

	def test_default_is_off(self, tmp_path, monkeypatch):
		assert self._parse(tmp_path, monkeypatch, []).no_card_back_images is False

	def test_flag_sets_namespace(self, tmp_path, monkeypatch):
		assert self._parse(tmp_path, monkeypatch, ["--no-card-back-images"]).no_card_back_images is True

	def test_config_key_flows_through(self, tmp_path, monkeypatch):
		cfg = tmp_path / "config.toml"
		cfg.write_text("no_card_back_images = true\n", encoding="utf-8")
		args = self._parse(tmp_path, monkeypatch, ["--config", str(cfg)])
		assert args.no_card_back_images is True

	def test_cli_beats_config(self, tmp_path, monkeypatch):
		cfg = tmp_path / "config.toml"
		cfg.write_text("no_card_back_images = false\n", encoding="utf-8")
		args = self._parse(tmp_path, monkeypatch, ["--config", str(cfg), "--no-card-back-images"])
		assert args.no_card_back_images is True


class TestDefaultVoidSlotImages:
	def test_fills_every_void_without_its_own_image(self):
		rain = pathlib.Path("/assets/waiting-rain_61.gif")
		assert default_void_slot_images([(0, 0), (3, 4)], {}, default_path=rain) == {(0, 0): rain, (3, 4): rain}

	def test_explicit_slot_image_on_a_void_wins(self):
		rain = pathlib.Path("/assets/waiting-rain_61.gif")
		mine = pathlib.Path("/assets/mine.jpg")
		assert default_void_slot_images([(0, 0), (1, 1)], {(0, 0): mine}, default_path=rain) == {(1, 1): rain}

	def test_non_void_cells_are_left_alone(self):
		rain = pathlib.Path("/assets/waiting-rain_61.gif")
		assert default_void_slot_images([], {(2, 2): pathlib.Path("/assets/x.jpg")}, default_path=rain) == {}

	def test_missing_asset_yields_nothing(self, monkeypatch):
		monkeypatch.setattr(backs, "default_void_image_path", lambda: None)
		assert default_void_slot_images([(0, 0)], {}) == {}

	def test_packaged_asset_is_shipped(self):
		path = backs.default_void_image_path()
		assert path is not None
		assert path.name == backs.DEFAULT_VOID_IMAGE_NAME
		assert path.is_file()
		with Image.open(path) as im:
			im.seek(0)
			assert im.convert("RGB").size == im.size

	def test_packaged_asset_is_the_default_choice(self, tmp_path):
		cell = (1, 2)
		assert default_void_slot_images([cell], {}) == {cell: backs.default_void_image_path()}
