"""The detectors a `scan` may run, by id (AG26; detectors A, AG28; B, AG29; C, AG30):
design §4.2's catalogue.
"""

from __future__ import annotations

from edumatcher.audit.service.detectors.catalogue_a import DETECTORS as _A
from edumatcher.audit.service.detectors.catalogue_b import DETECTORS as _B
from edumatcher.audit.service.detectors.catalogue_c import DETECTORS as _C
from edumatcher.audit.service.detectors.contract import Detector

REGISTRY: dict[str, type[Detector]] = {d.spec.id: d for d in (*_A, *_B, *_C)}
