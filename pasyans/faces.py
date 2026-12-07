"""
pasyans.faces -- native-resolution card faces, composed on first reveal.

The GUI generates a card's face the first time that card becomes visible, not at startup:
a game usually reveals only part of the deck, and one composite takes long enough that
building all ~78 up front would stall the window.  Those faces are shared between three
callers on different clocks -- the Tk main thread, which pastes them into
:class:`tk.PhotoImage` slots, the :class:`FaceWorker` thread, which composes them off
the UI, and the web bridge's HTTP worker threads, which resize, rotate and encode them
as PNG -- so the cache needs one owner and one locking rule.

That ownership is :class:`FaceStore`.  Before it existed, every caller repeated the same
three lines ("is it built? if not, compose it, then remember where it came from") and each
picked up the lock slightly differently; one of those variants took the non-reentrant lock
twice in the same call and hung the Tk main thread forever.  Now callers ask for a face and
the store decides whether that means composing one.

Like :mod:`pasyans.webview`, this module imports no imaging or GUI toolkit: faces are
opaque objects produced by the injected *compositor*, which keeps the store testable
without Pillow installed.  See ``utils/tests/test_layering.py``.
"""

from __future__ import annotations

import queue
import threading
from typing import Any

from .log import get_logger

_log = get_logger("faces")

#: Debug-dump labels for :meth:`FaceStore.source_of`.
UNSEEN = "unrevealed"
GENERATING = "generating"
GENERATED = "generated"
PRESET = "preset"
OUT_OF_RANGE = "out-of-range"


class FaceStore:
	"""Card faces by index, generated on demand and safe to share between threads.

	Args:
	    deck_size: Number of cards, i.e. indices ``0 .. deck_size - 1``.
	    compositor: Anything exposing ``generate_face(card) -> image``, normally a
	        :class:`~pasyans.compose.WedgeCompositor`.  Called at most once per card.
	    initial: Optional already-built faces, by index, standing in for faces supplied
	        from outside the compositor (there is currently no such source in the app --
	        the legacy pre-built ``RGCard-<i>.tiff`` set was retired along with
	        ``RGTCards/`` -- so this exists for tests and for embedding).

	Locking rules, which every method below obeys:
	    * ``_lock`` covers the face list and the source map alone, and is held for the
	      length of a list or dict lookup.  Nothing slow happens under it.
	    * Composition happens with ``_lock`` released, holding ``_compose_lock`` instead.
	      One composite takes long enough to be felt, and :meth:`get` is called on every
	      painted frame, so the Tk main thread must not queue behind PIL work started by an
	      HTTP worker.  ``_compose_lock`` still stops two callers from composing the same
	      card twice: the loser re-checks the cache once it gets in and finds the face.
	    * Lock order is always ``_compose_lock`` before ``_lock``, never the reverse, and no
	      method takes ``_compose_lock`` while holding ``_lock``.  That single ordering is
	      what makes the nesting inside :meth:`ensure` safe.
	    * Nothing may call back into the store while either lock is held.  Compositors are
	      pure with respect to this class; a compositor that queried the store would
	      self-deadlock.
	    * A face is immutable once composed.  :meth:`get` hands the object out under the
	      lock but callers keep using it after the lock is released -- which is only
	      sound because nobody writes to a face afterwards; they copy pixels out of it
	      into a ``PhotoImage`` or rotate it into a new image.
	"""

	def __init__(self, deck_size: int, compositor: Any, initial: list[Any] | None = None) -> None:
		self._faces: list[Any | None] = [None] * deck_size
		self._sources: dict[int, str] = {}
		if initial:
			upto = min(deck_size, len(initial))
			self._faces[:upto] = initial[:upto]
			self._sources.update({i: PRESET for i, f in enumerate(initial[:upto]) if f is not None})
		self._compositor = compositor
		self._lock = threading.Lock()
		# Composition runs under this instead of ``_lock``; see the locking rules above.
		self._compose_lock = threading.Lock()

	@property
	def deck_size(self) -> int:
		"""Number of card indices this store covers."""
		return len(self._faces)

	def _in_range(self, card: int) -> bool:
		"""True if *card* addresses a slot.

		Explicit rather than relying on ``list.__getitem__`` because a plain list happily
		wraps negatives, and card indices arrive from URLs: ``/card/-1.png`` must be a
		miss, not the back of the deck.
		"""
		return 0 <= card < len(self._faces)

	def get(self, card: int) -> Any | None:
		"""Return the face for *card*; ``None`` if unseen or out of range.

		Never generates anything: callers that merely draw what already exists (a match
		border, a repaint after a remote change) must not pay for a composite or block
		behind one.
		"""
		if not self._in_range(card):
			return None
		with self._lock:
			return self._faces[card]

	def ensure(self, card: int) -> bool:
		"""Make sure the face for *card* exists, composing it if it does not.

		Returns:
		    ``True`` if this call did the work, ``False`` if the face was already there.

		Raises:
		    IndexError: if *card* is not a valid index.  Unlike :meth:`get`, this cannot
		        be a silent miss: the caller asked for work to be done.
		"""
		with self._lock:
			if not self._in_range(card):
				raise IndexError(f"card index {card} outside a deck of {len(self._faces)}")
			if self._faces[card] is not None:
				return False
			self._sources[card] = GENERATING
		# The composition runs with the data lock released.  ``get`` and ``source_of`` are
		# read-only looks made on every painted frame, so they must never queue behind
		# CPU-bound PIL work.  ``_compose_lock`` keeps two callers from both paying for this
		# card: whoever loses the race finds the face published when it gets in.
		with self._compose_lock:
			with self._lock:
				if self._faces[card] is not None:
					return False
			face = self._compositor.generate_face(card)
			with self._lock:
				self._faces[card] = face
				self._sources[card] = GENERATED
		return True

	def source_of(self, card: int) -> str:
		"""Return how *card* got its face -- for the debug panel."""
		if not self._in_range(card):
			return OUT_OF_RANGE
		with self._lock:
			return self._sources.get(card, UNSEEN)


class FaceWorker:
	"""Composes requested faces on one background thread so the UI never waits on PIL.

	:class:`FaceStore` made composition *safe* from any thread; this class makes it
	comfortable: the caller hands over a card index and keeps painting, then collects
	finished work with :meth:`take_ready` from its own thread.  Publishing stays inside
	:class:`FaceStore` (atomically, under its data lock), so a drained card is either
	fully drawn or not drawn at all -- there is nothing to invalidate, because faces are
	append-only.

	One worker per store is enough: ``ensure`` serialises composites against each other
	on ``_compose_lock`` anyway, so extra threads would only lengthen the same queue.
	The thread is a daemon because a half-composed face is worthless across a shutdown:
	dying mid-composite cannot corrupt anything, since :class:`FaceStore` publishes
	atomically.
	"""

	def __init__(self, store: FaceStore) -> None:
		self._store = store
		self._requests: queue.Queue[int] = queue.Queue()
		self._lock = threading.Lock()
		self._pending: set[int] = set()
		self._ready: list[int] = []
		self._thread = threading.Thread(target=self._run, name="face-worker", daemon=True)
		self._thread.start()

	def request(self, card: int) -> bool:
		"""Ask for *card*'s face, composing it on the worker if it is missing.

		Never blocks beyond a dict lookup.  Repeated requests while a composite is in
		flight collapse into one job.

		Returns:
		    ``True`` if new work was queued -- the caller should show its "working"
		    affordance and wait for *card* to come back from :meth:`take_ready`.
		    ``False`` if nothing was needed: the face already exists or is being built.
		"""
		if self._store.get(card) is not None:
			return False
		with self._lock:
			if card in self._pending:
				return False
			self._pending.add(card)
		self._requests.put(card)
		return True

	def take_ready(self) -> list[int]:
		"""Drain and return every card whose composition attempt has finished.

		A card appears here whether its composite succeeded or failed -- check
		:meth:`FaceStore.get` before drawing.  A failure is logged by the worker and the
		card simply stays faceless until something asks again; the worker outlives it.
		"""
		with self._lock:
			ready, self._ready = self._ready, []
			return ready

	def _run(self) -> None:
		while True:
			card = self._requests.get()
			try:
				self._store.ensure(card)
			except Exception:  # noqa: BLE001 - the only composer there is must survive a bad picture
				_log.warning("could not compose the face for card %d", card, exc_info=True)
			with self._lock:
				self._pending.discard(card)
				self._ready.append(card)
