"""Share the offline service protocol and binary checks with the build runner."""

import hashlib

READY = "Braveheart offline service ready"
MISSING_SECRET = "The required stage secret did not resolve"


def sha(data):
    """Return the SHA-256 identifier used in the lock and image evidence."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def check_binary(blob, lock):
    """Match both the executable and the complete embedded net before use."""
    if sha(blob) != lock["executable_sha256"]:
        raise ValueError("The packaged executable differs from the reviewed engine")
    offset = lock["offset"]
    embedded = blob[offset : offset + lock["length"]]
    if len(embedded) != lock["length"] or sha(embedded) != lock["weights_sha256"]:
        raise ValueError("The packaged weights differ from the reviewed engine")


def positive_ints(**values):
    """Reject non-integer or nonpositive limits, including booleans."""
    for name, value in values.items():
        if type(value) is not int or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
