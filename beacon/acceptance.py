"""Check deployment evidence produced by the enrolled Braveheart handlers."""

import argparse
import json
import re
from pathlib import Path


LOCK = Path(__file__).with_name("weights.json")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
GAME_ID = re.compile(r"[A-Za-z0-9]{8}")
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
    game = receipt["archived_game"]
    if (game["completed"] is not True or game["result"] not in RESULTS or
            game["independent_readback"] is not True or not DIGEST.fullmatch(game["pgn_digest"])):
        raise ValueError("completed game and independent archive readback are required")
    if stage == "prod" and (game["live"] is not True or not GAME_ID.fullmatch(game["id"]) or
                            any(not isinstance(game[key], str) or game[key] in {"", "null"}
                                for key in ("pgn_version", "sidecar_version"))):
        raise ValueError("Production requires both archived versions of a completed live game")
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
