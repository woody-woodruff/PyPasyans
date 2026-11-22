"""
pasyans.deck -- Pasyans divination-deck engine.

Extracted verbatim from pasyans4.py during the P2 module split.
Contains the deck constants plus the two composition classes
(CardDataGenerator, WedgeCompositor).
"""

import math
import pathlib
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# ``compose_set`` lives in utils/ next to the package root.
_UTILS_DIR = pathlib.Path(__file__).resolve().parent.parent / "utils"
if str(_UTILS_DIR) not in sys.path:
	sys.path.insert(0, str(_UTILS_DIR))


############################################################################################################################
# CardDataGenerator
############################################################################################################################


class CardDataGenerator:
	"""Generate a randomised edge-value matrix for the full deck.

	Each card has four edges.  Values are drawn from the signed range
	``[-edge_range, -1] ∪ [1, edge_range]`` (zero is excluded so that no edge
	can trivially self-match).  Matches occur between adjacent cards when one
	card's edge value is the exact negative of its neighbour's touching edge.

	Args:
	    deck_size:        Number of cards in the deck.
	    edge_range:       Maximum absolute value of any edge number.
	    allow_duplicates: If ``True``, a single card may have the same value on
	                      more than one edge.  If ``False``, all four edges of
	                      each card are distinct.

	Attributes:
	    deck_size (int):        Stored deck size.
	    edge_range (int):       Stored edge range.
	    allow_duplicates (bool): Stored duplicate flag.

	Example::

	    gen = CardDataGenerator(25, edge_range=12, allow_duplicates=False)
	    card_list = gen.generate()   # shape (25, 4), dtype np.byte
	"""

	def __init__(
		self,
		deck_size: int,
		edge_range: int,
		allow_duplicates: bool,
		match_once: bool = False,
	) -> None:
		self.deck_size = deck_size
		self.edge_range = edge_range
		self.allow_duplicates = allow_duplicates
		# When True, cards are built so any two cards share at most one edge
		# magnitude, so a pair can match at most once (best-effort when the
		# magnitude pool is too small to satisfy every pair).
		self.match_once = match_once

		# Build the pool of candidate edge values: all non-zero signed integers
		# in [-edge_range, edge_range].  Symmetric so matches are always possible.
		self._pool = list(range(-edge_range, 0)) + list(range(1, edge_range + 1))

	def generate(self) -> np.ndarray:
		"""Return a ``(deck_size, 4)`` array of signed edge values.

		Each row is one card; each column is one edge (top / left / bottom / right
		by convention, matching the rotation maps in :func:`find_matches`).

		Returns:
		    numpy.ndarray: Shape ``(deck_size, 4)``, dtype ``np.byte``.

		Note:
		    The RNG state at call time determines the output.  Call
		    ``random.seed()`` before this method if you need a reproducible deck,
		    or rely on the system-entropy seeding in :func:`click_card` to keep
		    the mystical coupling intact.

		Raises:
		    ValueError: If ``allow_duplicates=False`` and ``edge_range < 4``
		                (fewer than 4 distinct values available for one card).
		"""
		if not self.allow_duplicates and len(self._pool) < 4:
			raise ValueError(
				f"edge_range={self.edge_range} provides only {len(self._pool)} "
				"distinct values but each card needs 4 unique edges when "
				"--no-duplicates is set.  Increase --edge-range to at least 4."
			)

		if self.match_once:
			return self._generate_match_once()

		result = np.zeros((self.deck_size, 4), dtype=np.byte)

		for card_idx in range(self.deck_size):
			if self.allow_duplicates:
				edges = [random.choice(self._pool) for _ in range(4)]
			else:
				edges = random.sample(self._pool, 4)
			result[card_idx] = edges

		return result

	def _generate_match_once(self) -> np.ndarray:
		"""Build a deck where any two cards share at most one edge magnitude.

		Two cards can only match on a magnitude they both carry (one signed +,
		the other -).  If every pair shares at most one magnitude, a pair can
		match at most once.  Each card uses four distinct magnitudes (one sign
		each), so a single card never carries both members of a +/- pair.

		The constraint is satisfied greedily.  When the magnitude pool is too
		small to honour it for every pair (few magnitudes, many cards), the
		least-overlapping candidate found is used instead, so a full deck is
		always produced ("complete as best we can").

		Returns:
		    numpy int8 array of shape (deck_size, 4), columns [T, L, B, R].
		"""
		mags = list(range(1, self.edge_range + 1))
		result = np.zeros((self.deck_size, 4), dtype=np.byte)
		used: list[set[int]] = []
		tries = 200  # attempts per card to find a <=1-overlap candidate

		for card_idx in range(self.deck_size):
			best: set[int] | None = None
			best_overlap = None
			for _ in range(tries):
				cand = set(random.sample(mags, 4))
				overlap = max((len(cand & c) for c in used), default=0)
				if overlap <= 1:
					best = cand
					break
				if best_overlap is None or overlap < best_overlap:
					best, best_overlap = cand, overlap
			# best is always set: either an acceptable candidate or the
			# least-overlapping one seen (and with cards empty the first
			# candidate has overlap 0).
			assert best is not None  # invariant above; keeps mypy honest
			used.append(best)
			edges = [random.choice((1, -1)) * m for m in best]
			random.shuffle(edges)
			result[card_idx] = edges

		return result


class WedgeCompositor:
	"""In-memory four-wedge compositor.

	Replaces BOTH pre-built card faces (``RGCard-<i>.tiff``) and the
	``RGTList.csv`` edge matrix: given a directory of numbered source images it
	builds the whole deck in memory at startup.

	Card-id convention (see pasyans-card-spec.md):
	    ``-n`` -> LEFT  half of source image ``n``
	    ``+n`` -> RIGHT half of source image ``n``
	Each face is four such wedges, placed in counter-clockwise slots
	top/left/bottom/right (plan id k lands at CCW slot k, the engine's
	convention — see the scan sheet's [T,L,B,R] wedge order).

	Deck discipline, enforced at construction and fatal if violated:
	  * every wedge is used exactly once across the 25 faces;
	  * no face carries both halves of the same source image.
	With 50 numbered sources that is exactly 100 wedges for 100 wedge slots, so
	a full deck consumes the pool precisely.

	Geometry lives in compose_set.py (single source of truth) -- this class only
	adapts it to the engine's ``generate_face`` / ``generate_back`` interface.
	"""

	def __init__(self, source_dir, card_size: int, seed=None, bg_colour=(15, 10, 30)) -> None:
		import compose_set as _cs

		self._cs = _cs
		self.card_size = card_size
		self.bg_colour = bg_colour
		self.pool = {}
		self.plan = None
		self._back: Image.Image | None = None

		#: absolute paths of the accepted source images (populated from the pool)
		self.source_images: list[pathlib.Path] = []

		if source_dir is None:
			print(
				"[WARN] WedgeCompositor with no --sources: faces will be procedural placeholders.",
				file=sys.stderr,
			)
			return

		try:
			self.pool = _cs.load_pool(pathlib.Path(source_dir))
		except _cs.DeckError as exc:
			print(f"[ERROR] {exc}", file=sys.stderr)
			raise SystemExit(1) from exc
		if len(self.pool) < 4:
			print(
				f"[ERROR] need >= 4 numbered sources, found {len(self.pool)} in {source_dir}",
				file=sys.stderr,
			)
			raise SystemExit(1)

		rng = random.Random(seed)
		try:
			self.plan = _cs.sample_set(rng, sorted(self.pool), DECK_SIZE)
		except _cs.DeckError as exc:
			print(f"[ERROR] cannot build a wedge deck: {exc}", file=sys.stderr)
			raise SystemExit(1) from exc

		problems = _cs.validate_plan(self.plan)
		if problems:
			for p in problems:
				print(f"[ERROR] {p}", file=sys.stderr)
			raise SystemExit(1)

		self.source_images = [self.pool[n].path for n in sorted(self.pool)]
		print(f"Wedge deck built in memory: {len(self.plan)} faces from {len(self.pool)} sources, every wedge used once.")

	# -- engine interface ----------------------------------------------------
	def card_ids(self, card_index: int) -> list[int] | None:
		"""The four signed card ids behind face *card_index* (debug/inspection)."""
		if not self.plan:
			return None
		return list(self.plan[card_index % len(self.plan)])

	def generate_face(self, card_index: int) -> Image.Image:
		"""Compose face *card_index* on the fly (RGB, sized for the board)."""
		if not self.plan:
			return Image.new("RGB", (self.card_size, self.card_size), self.bg_colour[:3])
		ids = self.plan[card_index % len(self.plan)]
		face = self._cs.compose_card(ids, self.pool).convert("RGB")
		if face.size != (self.card_size, self.card_size):
			face = face.resize((self.card_size, self.card_size), Image.Resampling.LANCZOS)
		return face

	def generate_back(self) -> Image.Image:
		"""Generate a decorative card-back image (face-down state).

		The pattern is a gold-on-indigo diamond lattice with a subtle radial
		vignette, giving the deck a mystical / tarot-like appearance.  Built
		once and cached in :attr:`_back`.

		Returns:
		    PIL.Image.Image: ``card_size × card_size`` RGB image.
		"""
		if self._back is not None:
			return self._back

		sz = self.card_size
		img = Image.new("RGB", (sz, sz), self.bg_colour)
		drw = ImageDraw.Draw(img)

		# --- diamond lattice -------------------------------------------
		step = max(sz // 8, 12)
		colour = (180, 145, 60)  # antique gold

		for gx in range(-step, sz + step, step):
			for gy in range(-step, sz + step, step):
				# alternate rows offset by half a step
				ox = step // 2 if ((gy // step) % 2) else 0
				cx, cy = gx + ox, gy
				hs = step // 3
				diamond = [
					(cx, cy - hs),
					(cx + hs, cy),
					(cx, cy + hs),
					(cx - hs, cy),
				]
				drw.polygon(diamond, outline=colour)

		# --- border frame -----------------------------------------------
		pad = max(sz // 20, 6)
		drw.rectangle([pad, pad, sz - pad - 1, sz - pad - 1], outline=colour, width=2)
		inner = pad * 2
		drw.rectangle(
			[inner, inner, sz - inner - 1, sz - inner - 1],
			outline=(120, 95, 35),
			width=1,
		)

		# --- radial vignette (darkens corners) -------------------------
		vignette = Image.new("L", (sz, sz), 0)
		vdrw = ImageDraw.Draw(vignette)
		cx_f, cy_f = sz / 2, sz / 2
		r_max = math.sqrt(cx_f**2 + cy_f**2)
		for rx in range(sz):
			for ry in range(sz):
				dist = math.sqrt((rx - cx_f) ** 2 + (ry - cy_f) ** 2)
				# brightness falls off quadratically from centre to corners
				bright = max(0, int(220 * (1 - (dist / r_max) ** 1.8)))
				vdrw.point((rx, ry), fill=bright)
		vignette = vignette.filter(ImageFilter.GaussianBlur(radius=sz // 8))

		# Blend the lattice darkened by the vignette mask
		darkened = Image.new("RGB", (sz, sz), (0, 0, 0))
		img = Image.composite(img, darkened, vignette)

		# Re-draw the border frame on top so the vignette doesn't dim it
		drw2 = ImageDraw.Draw(img)
		drw2.rectangle([pad, pad, sz - pad - 1, sz - pad - 1], outline=colour, width=2)
		drw2.rectangle(
			[inner, inner, sz - inner - 1, sz - inner - 1],
			outline=(120, 95, 35),
			width=1,
		)

		self._back = img
		return img


############################################################################################################################
# Constants
############################################################################################################################

GRID_SIZE: int = 5
DECK_SIZE: int = GRID_SIZE * GRID_SIZE
UNSET_CARD: int = -1
UNSET_ROT: int = -63
#: Highlight-border colour keyed by how many matches a card participates in.
MATCH_COLORS = {
	1: (127, 255, 127),  # green  — once
	2: (225, 225, 127),  # yellow — twice
	3: (255, 127, 127),  # red    — three times
	4: (127, 127, 255),  # blue   — four times (theoretical maximum)
}
# ---------------------------------------------------------------------------
# GUI colour palette  (dark mystical theme)
# ---------------------------------------------------------------------------
CLR_BG = "#0d0a1e"  #: Deep indigo — main window background.
CLR_SURFACE = "#1a1530"  #: Slightly lighter — frame / panel background.
CLR_GOLD = "#b49130"  #: Antique gold — accents, button text.
CLR_GOLD_LT = "#d4b94a"  #: Lighter gold — hover / active states.
CLR_TEXT = "#e8dfc0"  #: Warm parchment — primary text.
CLR_MUTED = "#7a7060"  #: Muted parchment — secondary / status text.
CLR_BORDER = "#3a3050"  #: Panel border colour.
