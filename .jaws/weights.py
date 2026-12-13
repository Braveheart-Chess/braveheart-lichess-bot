"""Read the published engine pin in the adjacent weights lock."""

import json
import re
from pathlib import Path

LOCK = Path(__file__).resolve().with_name("weights.json")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def load_lock():
    """Read a published engine pin and validate the embedded byte range."""
    lock = json.loads(LOCK.read_text())
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", lock["engine_version"]):
        raise ValueError("expected a published engine tag")
    for key in ("executable_sha256", "weights_sha256"):
        if not DIGEST.fullmatch(lock[key]):
            raise ValueError(f"invalid {key}")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", lock["net_id"]):
        raise ValueError("invalid embedded net ID")
    for key, minimum in (("offset", 0), ("length", 1)):
        if type(lock[key]) is not int or lock[key] < minimum:
            raise ValueError(f"invalid weights {key}")
    return lock
