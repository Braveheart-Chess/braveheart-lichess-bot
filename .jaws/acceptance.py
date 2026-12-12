"""Check deployment receipts with only the standard library and adjacent weights lock."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from uuid import UUID

# Deployment policy. These checks have no caller overrides.
LOCK = Path(__file__).resolve().with_name("weights.json")
MIN_BAKE_SECONDS = 300
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
RESULTS = {"1-0", "0-1", "1/2-1/2"}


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


def verify_production(receipt, image):
    """Bind independent archive readback to this approval and running image."""
    attempt = receipt["attempt"]
    if not isinstance(attempt, str) or str(UUID(attempt)) != attempt:
        raise ValueError("invalid deployment attempt")
    seconds = receipt["bake_seconds"]
    if (
        receipt["identity_verified"] is not True
        or type(seconds) is not int
        or seconds < MIN_BAKE_SECONDS
    ):
        raise ValueError("expected bot identity and uninterrupted five-minute bake required")
    probe = receipt["archive_probe"]
    body = json.dumps(
        dict(attempt=attempt, image_digest=image, phase="forward", schema=1),
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    version = probe["version"]
    if (
        probe["independent_readback"] is not True
        or not isinstance(version, str)
        or version.strip().lower() in ("", "null")
        or probe["sha256"] != "sha256:" + hashlib.sha256(body).hexdigest()
    ):
        raise ValueError("expected exact-version readback of the deployment archive probe")


def verify_development(game):
    """Require an independently read, completed offline game."""
    if (
        game["completed"] is not True
        or game["result"] not in RESULTS
        or game["independent_readback"] is not True
        or not DIGEST.fullmatch(game["pgn_digest"])
    ):
        raise ValueError("completed game and independent archive readback are required")
    if game["live"] is not False:
        raise ValueError("Development requires the enrolled offline smoke game")


def verify(stage, image, receipt, lock):
    """Check the common deployment identity before applying stage-specific gates.

    Args:
        stage: Expected environment, dev or prod.
        image: Submitted OCI digest.
        receipt: Evidence from the enrolled handler.
        lock: Published engine and weights selected at the reviewed revision.

    Raises:
        ValueError: The deployment or stage evidence fails a gate.
        KeyError: A required field is missing.
        TypeError: A field has an incompatible type.
    """
    if (
        stage not in ("dev", "prod")
        or not DIGEST.fullmatch(image)
        or receipt["image_digest"] != image
        or receipt["stage"] != stage
    ):
        raise ValueError("receipt does not match the deployed image and stage")
    expected = {
        "engine_release": lock["engine_version"],
        "executable_digest": lock["executable_sha256"],
        "effective_weights_digest": lock["weights_sha256"],
    }
    if any(receipt[field] != value for field, value in expected.items()):
        raise ValueError("running engine or weights differ from this revision's published release")
    if receipt["ready"] is not True or receipt["single_healthy_target"] is not True:
        raise ValueError("the enrolled bot must be ready and healthy")
    if stage == "prod":
        verify_production(receipt, image)
    else:
        verify_development(receipt["archived_game"])


def main():
    """Emit the worker's pass response only after every required check succeeds."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("dev", "prod"), required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    try:
        verify(args.stage, args.image, json.loads(args.receipt.read_text()), load_lock())
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"Braveheart acceptance held: {error}\n")
    print(json.dumps({"outcome": "pass", "stage": args.stage, "image_digest": args.image}))


if __name__ == "__main__":
    main()
