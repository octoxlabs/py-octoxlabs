"""Waiting for server-side work by asking for its state: the server pushes progress only to browser sessions."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

from octoxlabs.exceptions import WaitTimeoutError

T = TypeVar("T")


def wait_until(
    read: Callable[[], T],
    finished: Callable[[T], bool],
    *,
    interval: float,
    timeout: float | None,
    on_update: Callable[[T], None] | None,
    what: str,
) -> T:
    """Call ``read`` every ``interval`` seconds until ``finished`` holds for its result, and return the result.

    Raises:
        WaitTimeoutError: Not finished within ``timeout`` seconds; ``last`` holds the last result.
        ValueError: ``interval`` or ``timeout`` is not greater than 0.
    """
    if interval <= 0:
        raise ValueError(f"interval must be greater than 0, got {interval}")
    if timeout is not None and timeout <= 0:
        raise ValueError(f"timeout must be greater than 0, got {timeout}")
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        state = read()
        if on_update is not None:
            on_update(state)
        if finished(state):
            return state
        pause = interval
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WaitTimeoutError(f"{what} did not finish within {timeout:g} seconds", last=state)
            pause = min(interval, remaining)
        time.sleep(pause)
