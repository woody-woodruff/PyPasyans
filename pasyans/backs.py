"""GUI card-backs — a concern fully decoupled from decks, cards and images.

A back is chosen purely by **(slot position, session seed)** and never by which
card occupies the slot, so supplying backs alongside any set changes nothing about
the deck artifacts. The same primitives serve both the Tk app and the web server.

Sources are disk-agnostic: stills and animated GIFs alike load through PIL and are
carried as ``frames`` + ``durations`` so animation survives end-to-end. When no
back files exist anywhere, callers fall back to the procedural lattice drawn here.
"""

import hashlib
import math
import mimetypes
import pathlib
from collections.abc import Iterable, Sequence

from PIL import Image, ImageDraw, ImageFilter

# --------------------------------------------------------------------------- #
# Bundled defaults                                                             #
# --------------------------------------------------------------------------- #
#: Card-back images shipped inside the package (``pasyans/web/``), consulted in
#: this order when the player has configured no back images of their own.
DEFAULT_BACK_NAMES: tuple[str, ...] = (
	"waiting-gears.gif",
	"waiting-small-wheel.gif",
	"waiting-big-wheel.gif",
)


def default_back_dir() -> pathlib.Path:
	"""Directory holding the packaged default card-back images."""
	return pathlib.Path(__file__).resolve().parent / "web"


def default_back_paths() -> list[pathlib.Path]:
	"""Existing paths of the bundled defaults, in DEFAULT_BACK_NAMES order."""
	web = default_back_dir()
	return [web / name for name in DEFAULT_BACK_NAMES if (web / name).is_file()]


#: Packaged image shown by void slots that have no explicit ``--slot-img``.
DEFAULT_VOID_IMAGE_NAME = "waiting-rain_61.gif"


def default_void_image_path() -> pathlib.Path | None:
	"""Path of the packaged void-slot image, or ``None`` when it is not shipped."""
	path = default_back_dir() / DEFAULT_VOID_IMAGE_NAME
	return path if path.is_file() else None


# --------------------------------------------------------------------------- #
# Procedural back (extracted verbatim from WedgeCompositor.generate_back)      #
# --------------------------------------------------------------------------- #
def draw_procedural_back(sz: int, bg: tuple[int, int, int] = (15, 10, 30)) -> Image.Image:
	"""Gold-on-indigo diamond lattice with a radial vignette.

	Deterministic: identical output for a given size/background, matching the
	historic ``WedgeCompositor.generate_back()`` pixel-for-pixel.
	"""
	img = Image.new("RGB", (sz, sz), bg)
	drw = ImageDraw.Draw(img)

	step = max(sz // 8, 12)
	colour = (180, 145, 60)  # antique gold

	for gx in range(-step, sz + step, step):
		for gy in range(-step, sz + step, step):
			ox = step // 2 if ((gy // step) % 2) else 0
			cx, cy = gx + ox, gy
			hs = step // 3
			diamond = [(cx, cy - hs), (cx + hs, cy), (cx, cy + hs), (cx - hs, cy)]
			drw.polygon(diamond, outline=colour)

	pad = max(sz // 20, 6)
	drw.rectangle([pad, pad, sz - pad - 1, sz - pad - 1], outline=colour, width=2)
	inner = pad * 2
	drw.rectangle([inner, inner, sz - inner - 1, sz - inner - 1], outline=(120, 95, 35), width=1)

	vignette = Image.new("L", (sz, sz), 0)
	vdrw = ImageDraw.Draw(vignette)
	cx_f, cy_f = sz / 2, sz / 2
	r_max = math.sqrt(cx_f**2 + cy_f**2)
	for rx in range(sz):
		for ry in range(sz):
			dist = math.sqrt((rx - cx_f) ** 2 + (ry - cy_f) ** 2)
			bright = max(0, int(220 * (1 - (dist / r_max) ** 1.8)))
			vdrw.point((rx, ry), fill=bright)
	vignette = vignette.filter(ImageFilter.GaussianBlur(radius=sz // 8))

	darkened = Image.new("RGB", (sz, sz), (0, 0, 0))
	img = Image.composite(img, darkened, vignette)

	drw2 = ImageDraw.Draw(img)
	drw2.rectangle([pad, pad, sz - pad - 1, sz - pad - 1], outline=colour, width=2)
	drw2.rectangle([inner, inner, sz - inner - 1, sz - inner - 1], outline=(120, 95, 35), width=1)
	return img


# --------------------------------------------------------------------------- #
# Assets                                                                       #
# --------------------------------------------------------------------------- #
def _mime_for(path: pathlib.Path) -> str:
	return mimetypes.guess_type(str(path))[0] or "application/octet-stream"


def _read_asset(path: pathlib.Path) -> "BackAsset":
	raw = path.read_bytes()
	with Image.open(path) as im:
		n = getattr(im, "n_frames", 1)
		frames, durations = [], []
		for i in range(n):
			im.seek(i)
			frames.append(im.convert("RGBA").copy())
			durations.append(int(im.info.get("duration", 100) or 100))
	mime = _mime_for(path)
	if n > 1:
		# Animated: keep original bytes so the browser animates without re-encoding.
		return BackAsset(kind="animated", mime=mime, raw=raw, frames=frames, durations=durations)
	return BackAsset(kind="static", mime=mime, raw=raw, frames=frames[:1], durations=durations[:1])


class BackAsset:
	"""One selectable back: a still or an animation, carried uniformly."""

	def __init__(
		self,
		*,
		kind: str,
		mime: str,
		raw: bytes,
		frames: list[Image.Image],
		durations: list[int],
	) -> None:
		self.kind = kind  # 'static' | 'animated'
		self.mime = mime  # e.g. 'image/gif', 'image/png'
		self.raw = raw  # original file bytes (passthrough), or None
		self.frames = frames  # list[PIL.Image]; length 1 for static
		self.durations = durations  # ms per frame

	@classmethod
	def from_file(cls, path: pathlib.Path) -> "BackAsset":
		return _read_asset(pathlib.Path(path))

	@classmethod
	def procedural(
		cls,
		sz: int = 440,
		bg: tuple[int, int, int] = (15, 10, 30),
	) -> "BackAsset":
		img = draw_procedural_back(sz, bg)
		import io

		buf = io.BytesIO()
		img.save(buf, format="PNG")
		return cls(kind="static", mime="image/png", raw=buf.getvalue(), frames=[img], durations=[0])

	def png_bytes(self) -> bytes:
		"""Render the first frame as PNG (for procedural/static serving)."""
		import io

		buf = io.BytesIO()
		self.frames[0].convert("RGB").save(buf, format="PNG")
		return buf.getvalue()

	def fingerprint(self) -> str:
		src = self.raw if self.raw is not None else self.png_bytes()
		return hashlib.sha256(src).hexdigest()[:16]


# --------------------------------------------------------------------------- #
# Sources & discovery                                                          #
# --------------------------------------------------------------------------- #
def discover_back_paths(roots: Iterable[str | pathlib.Path]) -> list[pathlib.Path]:
	"""Auto-discover back files under ``<root>/backs/`` for every root.

	Disk-agnostic: any file PIL can open qualifies regardless of extension.
	Returns de-duplicated paths in stable order.
	"""
	found, seen = [], set()
	for root in roots:
		sub = pathlib.Path(root) / "backs"
		if not sub.is_dir():
			continue
		for p in sorted(sub.iterdir()):
			if not p.is_file():
				continue
			rp = p.resolve()
			if rp in seen:
				continue
			try:
				with Image.open(p):
					pass
			except (OSError, SyntaxError):
				continue
			seen.add(rp)
			found.append(p)
	return found


def build_assets(
	*,
	roots: Iterable[str | pathlib.Path] = (),
	extra_dirs: Iterable[str | pathlib.Path] = (),
	sz: int = 440,
	bg: tuple[int, int, int] = (15, 10, 30),
	use_images: bool = True,
) -> list[BackAsset]:
	"""Collect card-back assets.

	``use_images=False`` ignores every image source and yields only the
	procedural patterned back. Otherwise explicit/discovered images win; with
	none found the bundled defaults in ``pasyans/web`` are used, and only if
	even those are missing does the procedural back remain. Never empty.
	"""
	if not use_images:
		return [BackAsset.procedural(sz=sz, bg=bg)]
	paths = list(discover_back_paths(roots))
	for d in extra_dirs:
		d = pathlib.Path(d)
		if d.is_dir():
			for p in sorted(d.iterdir()):
				if p.is_file() and p not in paths:
					try:
						with Image.open(p):
							pass
					except (OSError, SyntaxError):
						continue
					paths.append(p)
		elif d.is_file():
			paths.append(d)
	if not paths:
		paths = default_back_paths()  # D) nothing configured -> bundled defaults
	assets = [_read_asset(p) for p in paths]
	if not assets:
		assets = [BackAsset.procedural(sz=sz, bg=bg)]  # E) fallback to procedural
	return assets


# --------------------------------------------------------------------------- #
# Assignment — keyed ONLY by (slot, seed), never by card/image id              #
# --------------------------------------------------------------------------- #
class BackAssigner:
	"""Deterministically maps a board slot to an asset index.

	Same seed + same ``(x, y)`` => same back on every client (Tk and Web agree),
	yet the choice is independent of which card sits there.
	"""

	def __init__(self, assets: Sequence[BackAsset], seed: int = 0):
		self.assets = list(assets)
		self.seed = int(seed)

	def __len__(self) -> int:
		return len(self.assets)

	def assign(self, x: int, y: int) -> BackAsset:
		if len(self.assets) == 1:
			return self.assets[0]
		key = f"{self.seed}:{x}:{y}".encode()
		idx = int.from_bytes(hashlib.sha256(key).digest()[:4], "big") % len(self.assets)
		return self.assets[idx]


def build_back_assigner(
	*,
	roots: Iterable[str | pathlib.Path] = (),
	extra_dirs: Iterable[str | pathlib.Path] = (),
	seed: int = 0,
	sz: int = 440,
	bg: tuple[int, int, int] = (15, 10, 30),
	use_images: bool = True,
) -> BackAssigner:
	"""Discover/load back assets and wrap them in a seeded, slot-keyed assigner."""
	assets = build_assets(roots=roots, extra_dirs=extra_dirs, sz=sz, bg=bg, use_images=use_images)
	return BackAssigner(assets, seed=seed)
