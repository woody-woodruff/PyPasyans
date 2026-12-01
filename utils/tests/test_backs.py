"""Tests for the decoupled GUI card-back seam (pasyans/backs.py)."""

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root

import numpy as np
from PIL import Image

from pasyans import backs as B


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
	def test_fallback_to_procedural(self, tmp_path):
		assets = B.build_assets(roots=[tmp_path])
		assert len(assets) == 1 and assets[0].kind == "static"

	def test_extra_dirs_used(self, tmp_path):
		d = tmp_path / "explicit"
		d.mkdir()
		(d / "x.png").write_bytes(_png_bytes((5, 5, 5)))
		assets = B.build_assets(roots=[], extra_dirs=[d])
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
