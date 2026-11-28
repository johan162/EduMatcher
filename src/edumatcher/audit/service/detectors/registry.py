"""The detectors a `scan` may run, by id (AG26).

The release ships none: AG28-AG30 add them. Until then the behavioural
lane is unavailable, and a profile naming a detector is refused.
"""

from __future__ import annotations

from edumatcher.audit.service.detectors.contract import Detector

REGISTRY: dict[str, type[Detector]] = {}
