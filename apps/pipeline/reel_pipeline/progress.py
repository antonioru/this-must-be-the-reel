"""How far a long piece of work is, as lines of the log.

The page shows them (apps/ui/reel_ui/jobs.py), so their wording is fixed.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

log = logging.getLogger(__name__)


def counter(did: str, total: float, unit: str) -> Callable[[float], None]:
    """Give what logs how much of it is done, once a second at most, and its end.

    As in "heard 40 of 512 seconds".
    """
    last, ended = time.monotonic(), False

    def count(done: float) -> None:
        nonlocal last, ended
        now = time.monotonic()
        if not ended and (now - last >= 1 or done >= total):
            last, ended = now, done >= total
            log.info("%s %d of %d %s", did, min(done, total), total, unit)

    return count
