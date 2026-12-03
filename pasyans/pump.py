"""Headless command dispatch — the model-mutation layer extracted from ``pasyans4``.

The Tk front-end owns *how* a click or reset is rendered; this module owns *what* a
command *means*, so dispatcher ordering and command-to-action mapping can be unit-tested
without a GUI. The sinks (``click`` / ``reset``) are injected by the caller, which lets a
test drive the whole pipeline with stubs while production wires them to the real canvas
helpers.
"""

from __future__ import annotations

from collections.abc import Callable

from pasyans.events import Command, EventBus, LocalClick, RemoteClick, Reset

#: Applies a single board click at grid coordinates ``(x, y)``.
ClickSink = Callable[[int, int], None]
#: Starts a fresh deal.
ResetSink = Callable[[], None]


def apply_command(command: Command, *, click: ClickSink, reset: ResetSink) -> None:
	"""Translate one command into a sink call.

	``LocalClick`` and ``RemoteClick`` both map to ``click(x, y)``; ``Reset`` calls
	``reset()``. ``OperatorReply`` is intentionally ignored here -- it is delivered
	straight onto the SSE stream by the pairing store, so there is nothing for the
	desktop side to act on.
	"""
	if isinstance(command, (LocalClick, RemoteClick)):
		click(command.x, command.y)
	elif isinstance(command, Reset):
		reset()
	# OperatorReply: no-op on the desktop side (already broadcast by the store).


def dispatch(bus: EventBus, *, click: ClickSink, reset: ResetSink) -> int:
	"""Drain ``bus`` FIFO and apply every command; return how many were applied.

	The drain happens outside the bus lock (``EventBus.drain`` snapshots the queue), so a
	slow sink cannot stall publishers.
	"""
	applied = 0
	for command in bus.drain():
		apply_command(command, click=click, reset=reset)
		applied += 1
	return applied
