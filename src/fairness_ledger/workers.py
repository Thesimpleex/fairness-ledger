"""Worker processes for the commands that read many filings."""

from __future__ import annotations

import signal
from concurrent.futures import ProcessPoolExecutor


def _leave_interrupts_to_the_parent() -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def process_pool(workers: int | None = None) -> ProcessPoolExecutor:
    """A pool whose workers print nothing on Ctrl-C; the main process ends the command."""
    return ProcessPoolExecutor(workers, initializer=_leave_interrupts_to_the_parent)
