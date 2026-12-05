"""Integration tests for the web ``/back`` route (face-down = unassigned slot)."""

import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root

from PIL import Image

from pasyans import backs as B
from pasyans.webserver import PairingStore, start_server


def _serve(back_assigner=None):
	store = PairingStore()
	store.open_session()
	srv = start_server(store, 0, back_assigner=back_assigner)
	return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _approve(base):
	req = urllib.request.Request(
		f"{base}/pair",
		method="POST",
		data=json.dumps({"name": "gina"}).encode(),
		headers={"Content-Type": "application/json"},
	)
	with urllib.request.urlopen(req, timeout=5) as resp:
		token = json.loads(resp.read())["id"]
	body = json.dumps({"id": token, "allow_edits": True, "allow_play": True}).encode()
	req = urllib.request.Request(
		f"{base}/operator/approve",
		method="POST",
		data=body,
		headers={"Content-Type": "application/json"},
	)
	with urllib.request.urlopen(req, timeout=5) as resp:
		resp.read()
	return token


def _get(url):
	try:
		with urllib.request.urlopen(url, timeout=5) as r:
			return r.status, r.headers.get("content-type"), r.read()
	except urllib.error.HTTPError as e:
		return e.code, e.headers.get("content-type"), e.read()


def _gif_bytes():
	a, b = Image.new("P", (24, 24)), Image.new("P", (24, 24))
	a.putpalette([255, 0, 0] * 256)
	b.putpalette([0, 0, 255] * 256)
	buf = io.BytesIO()
	a.save(buf, format="GIF", save_all=True, append_images=[b], duration=[80, 120], loop=0)
	return buf.getvalue()


class TestBackRoute:
	def test_procedural_served_as_png(self):
		asg = B.build_back_assigner(roots=[], seed=1, use_images=False)  # images off -> procedural
		srv, base = _serve(asg)
		try:
			tok = _approve(base)
			code, ctype, body = _get(f"{base}/back/0/0.png?token={tok}")
			assert code == 200 and "image/png" in ctype
			assert body[:8] == b"\x89PNG\r\n\x1a\n"
		finally:
			srv.shutdown()
			srv.server_close()

	def test_no_config_serves_bundled_default_gif(self):
		asg = B.build_back_assigner(roots=[], seed=1)  # nothing configured -> bundled backs
		srv, base = _serve(asg)
		try:
			tok = _approve(base)
			code, ctype, body = _get(f"{base}/back/0/0.gif?token={tok}")
			assert code == 200 and "image/gif" in ctype
			assert body[:3] == b"GIF"
		finally:
			srv.shutdown()
			srv.server_close()

	def test_requires_approval(self):
		asg = B.build_back_assigner(roots=[])
		srv, base = _serve(asg)
		try:
			code, _, _ = _get(f"{base}/back/0/0.png")  # no token
			assert code == 401
		finally:
			srv.shutdown()
			srv.server_close()

	def test_bad_coords_400(self):
		asg = B.build_back_assigner(roots=[])
		srv, base = _serve(asg)
		try:
			tok = _approve(base)
			code, _, _ = _get(f"{base}/back/q/w.png?token={tok}")
			assert code == 400
		finally:
			srv.shutdown()
			srv.server_close()

	def test_no_provider_503(self):
		srv, base = _serve(None)  # no back_assigner attached
		try:
			tok = _approve(base)
			code, _, _ = _get(f"{base}/back/0/0.png?token={tok}")
			assert code == 503
		finally:
			srv.shutdown()
			srv.server_close()

	def test_gif_passthrough_animates(self, tmp_path):
		root = tmp_path / "imgset"
		(root / "backs").mkdir(parents=True)
		raw = _gif_bytes()
		(root / "backs" / "anim.gif").write_bytes(raw)
		asg = B.build_back_assigner(roots=[root], seed=3)
		srv, base = _serve(asg)
		try:
			tok = _approve(base)
			code, ctype, body = _get(f"{base}/back/1/1.png?token={tok}")
			assert code == 200 and "image/gif" in ctype
			assert body == raw  # original bytes preserved for native browser animation
		finally:
			srv.shutdown()
			srv.server_close()
