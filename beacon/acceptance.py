"""Check deployment evidence produced by the enrolled Braveheart handlers."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from uuid import UUID


LOCK = Path(__file__).with_name("weights.json")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
RESULTS = {"1-0", "0-1", "1/2-1/2"}


def verify(stage, image, receipt, lock):
    if stage not in ("dev", "prod") or not DIGEST.fullmatch(image) or receipt["image_digest"] != image or receipt["stage"] != stage:
        raise ValueError("receipt does not match the deployed image and stage")
    expected = {"engine_release": lock["engine_version"], "executable_digest": lock["executable_sha256"],
                "effective_weights_digest": lock["weights_sha256"]}
    if any(receipt[field] != value for field, value in expected.items()):
        raise ValueError("running engine or weights differ from this revision's published release")
    if receipt["ready"] is not True or receipt["single_healthy_target"] is not True:
        raise ValueError("the enrolled bot must be ready and healthy")
    if stage == "prod":
        attempt = receipt["attempt"]
        if not isinstance(attempt, str) or str(UUID(attempt)) != attempt:
            raise ValueError("invalid deployment attempt")
        seconds = receipt["bake_seconds"]
        if receipt["identity_verified"] is not True or type(seconds) is not int or seconds < 300:
            raise ValueError("expected bot identity and uninterrupted five-minute bake required")
        probe = receipt["archive_probe"]
        body = json.dumps(dict(attempt=attempt, image_digest=image, phase="forward", schema=1),
                          sort_keys=True, separators=(",", ":")).encode()
        version = probe["version"]
        if (probe["independent_readback"] is not True or not isinstance(version, str)
                or not version.strip() or version.strip().lower() == "null"
                or probe["sha256"] != "sha256:" + hashlib.sha256(body).hexdigest()):
            raise ValueError("expected exact-version readback of the deployment archive probe")
        return
    game = receipt["archived_game"]
    if (game["completed"] is not True or game["result"] not in RESULTS or
            game["independent_readback"] is not True or not DIGEST.fullmatch(game["pgn_digest"])):
        raise ValueError("completed game and independent archive readback are required")
    if stage == "dev" and game["live"] is not False:
        raise ValueError("Development requires the enrolled offline smoke game")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("dev", "prod"), required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    try:
        verify(args.stage, args.image, json.loads(args.receipt.read_text()), json.loads(LOCK.read_text()))
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(1, f"Braveheart acceptance held: {error}\n")
    print(json.dumps({"outcome": "pass", "stage": args.stage, "image_digest": args.image}))


if __name__ == "__main__":
    main()
