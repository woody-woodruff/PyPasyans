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

from pasyans.imageio import DEFAULT_FRAME_MS, MIN_FRAME_MS, iter_frames, readable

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
	frames, durations = [], []
	for frame, duration in iter_frames(path, mode="RGBA"):
		frames.append(frame)
		durations.append(duration)
	mime = _mime_for(path)
	if len(frames) > 1:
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
		self._sized: dict[int, list[Image.Image]] = {}  # edge length -> frames ready to paste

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

	def sized_frames(self, size: int) -> list[Image.Image]:
		"""Every frame resized to a *size* square and flattened onto opaque RGB, ready to paste into a card slot.

		The board mutates one image per slot in place, so what it needs is finished pixels rather than an
		asset to interpret -- and because the same artwork covers many slots, the work is remembered per
		size instead of redone on every tick.
		"""
		cached = self._sized.get(size)
		if cached is None:
			cached = [frame.resize((size, size), Image.Resampling.LANCZOS).convert("RGB") for frame in self.frames]
			self._sized[size] = cached
		return cached


# --------------------------------------------------------------------------- #
# Animation clock                                                              #
# --------------------------------------------------------------------------- #
def frame_durations_ms(asset: BackAsset) -> list[int]:
	"""One millisecond duration per frame of *asset*.

	An asset can be assembled by hand from anything -- :meth:`BackAsset.procedural` hands
	back a lone zero -- so its two lists are not promised to each other.  Drawing needs
	exactly one timing per frame, so a missing timing takes the default and a spare is
	dropped rather than animating a frame that is not there.
	"""
	durations = [max(MIN_FRAME_MS, int(d)) for d in asset.durations[: len(asset.frames)]]
	durations += [DEFAULT_FRAME_MS] * (len(asset.frames) - len(durations))
	return durations


def total_duration_ms(asset: BackAsset) -> int:
	"""Milliseconds for one whole turn of *asset*; a still takes none, so nothing ticks."""
	if len(asset.frames) <= 1:
		return 0
	return sum(frame_durations_ms(asset))


def frame_index_at(asset: BackAsset, elapsed_ms: int) -> int:
	"""Which frame of *asset* shows *elapsed_ms* after the animation began.

	Elapsed time is folded into a single cycle, because the loop repeats forever and
	sticking on the last frame would freeze the animation instead.  A still answers ``0``
	no matter what the clock says, which is what lets one timer drive every slot on the
	table through this one call rather than special-casing stills at each draw site.
	"""
	durations = frame_durations_ms(asset)
	if len(durations) <= 1:
		return 0
	offset = elapsed_ms % sum(durations)
	index = 0
	while index < len(durations) - 1 and offset >= durations[index]:
		offset -= durations[index]
		index += 1
	return index


def next_frame_delay_ms(asset: BackAsset, elapsed_ms: int) -> int:
	"""Milliseconds until *asset* shows a different frame than it does at *elapsed_ms*.

	A scheduler asking "when shall I wake up?" needs this rather than a guess, because
	frame lengths inside one animation routinely differ -- waking on a fixed cadence either
	lags behind short frames or repaints the same frame over and over.  A still answers
	``0``, telling the caller there is nothing to wait for.
	"""
	durations = frame_durations_ms(asset)
	if len(durations) <= 1:
		return 0
	total = sum(durations)
	offset = elapsed_ms % total
	for duration in durations:
		if offset < duration:
			return duration - offset
		offset -= duration
	return durations[-1]  # unreachable: offset is already folded into one cycle


# --------------------------------------------------------------------------- #
# Sources & discovery                                                          #
# --------------------------------------------------------------------------- #
def discover_back_paths(roots: Iterable[str | pathlib.Path]) -> list[pathlib.Path]:
	"""Auto-discover back files under ``<root>/backs/`` for every root.

	Disk-agnostic: any file PIL can actually decode qualifies, whatever its extension.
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
			if not readable(p):
				continue
			seen.add(rp)
			found.append(p)
	return found


#: What goes on the back of a card.  See :func:`build_assets`.
BACK_MODES = ("pattern", "gifs", "sources")


def _is_animated(path: pathlib.Path) -> bool:
	"""True if *path* holds more than one frame -- a GIF or animated WebP."""
	try:
		with Image.open(path) as im:
			return int(getattr(im, "n_frames", 1)) > 1
	except Exception:  # noqa: BLE001 - unreadable here just means "not an animation"
		return False


def build_assets(
	*,
	roots: Iterable[str | pathlib.Path] = (),
	extra_dirs: Iterable[str | pathlib.Path] = (),
	sz: int = 440,
	bg: tuple[int, int, int] = (15, 10, 30),
	mode: str = "pattern",
) -> list[BackAsset]:
	"""Collect card-back assets for one of :data:`BACK_MODES`.

	``pattern`` -- the default -- ignores every image source and yields only the
	procedural patterned back, so a fresh game looks like a deck rather than like
	whatever art happened to be lying around.  ``gifs`` offers the bundled default
	backs that actually move, which the assigner then spreads across slots by seed;
	``sources`` is the opt-in for your own art, where explicit or discovered images
	win and the bundled defaults cover you when none were found.

	Any mode left with nothing usable returns the procedural back, so the result is
	never empty.
	"""
	if mode not in BACK_MODES:
		raise ValueError(f"unknown card-back mode {mode!r}, expected one of {'/'.join(BACK_MODES)}")
	pattern = [BackAsset.procedural(sz=sz, bg=bg)]
	if mode == "pattern":
		return pattern

	paths = list(discover_back_paths(roots))
	for d in extra_dirs:
		d = pathlib.Path(d)
		if d.is_dir():
			for p in sorted(d.iterdir()):
				if p.is_file() and p not in paths and readable(p):
					paths.append(p)
		elif d.is_file():
			paths.append(d)

	if mode == "gifs":
		candidates = [*default_back_paths(), *paths]
		pool = [p for i, p in enumerate(candidates) if p not in candidates[:i] and _is_animated(p)]
	else:
		pool = paths or default_back_paths()

	# Re-check before reading: a header that overstates its body survives identification and only
	# fails partway through _read_asset, so gate on an actual decode here too.
	assets = []
	for p in pool:
		if not readable(p):
			continue
		try:
			assets.append(_read_asset(p))
		except Exception:  # noqa: BLE001 - a file that dies partway through its frames is simply not a back
			continue
	return assets or pattern  # nothing usable -> procedural, never empty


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
	mode: str = "pattern",
) -> BackAssigner:
	"""Discover/load back assets for *mode* and wrap them in a seeded, slot-keyed assigner."""
	assets = build_assets(roots=roots, extra_dirs=extra_dirs, sz=sz, bg=bg, mode=mode)
	return BackAssigner(assets, seed=seed)
