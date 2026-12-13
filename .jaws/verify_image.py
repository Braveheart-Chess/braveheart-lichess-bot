#!/usr/bin/env python3
"""Smoke test the image JAWS built, with all container networking disabled."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from acceptance import DIGEST, RESULTS, load_lock
from build import ROOT, engine_settings
from runtime import MISSING_SECRET, READY, positive_ints, sha

# Runner time limits and readiness polling. Never change network or pull policy.
COMMAND_SECONDS = 120
STARTUP_SECONDS = 30
SMOKE_SECONDS = 90
POLL_MS = 250
LOG_SECONDS = 10
CLEANUP_SECONDS = 20


def command(*args, timeout=COMMAND_SECONDS, text=True):
    """Capture stdout and propagate command failures to the workflow."""
    return subprocess.run(args, check=True, capture_output=True, text=text, timeout=timeout).stdout


def wait_ready(container):
    """Require the offline readiness line while the original service stays up."""
    deadline = time.monotonic() + STARTUP_SECONDS
    while READY not in command("docker", "logs", container, timeout=LOG_SECONDS).splitlines():
        if (
            command("docker", "inspect", "--format", "{{.State.Running}}", container).strip()
            != "true"
        ):
            raise ValueError("Offline service exited before readiness")
        if time.monotonic() >= deadline:
            raise ValueError("Offline readiness timed out")
        time.sleep(POLL_MS / 1000)


def run_smoke(image_id, settings):
    """Prove missing-secret rejection, then test the isolated service with a fixture."""
    flags = ["--pull", "never", "--network", "none", "--platform", "linux/amd64"]
    flags.extend(["--tmpfs", "/tmp:rw,mode=1777,size=64m", "--env", "LICHESS_ENABLED=false"])
    flags.extend(["--env", f"ENGINE_HASH_MB={settings['hash_mb']}"])
    flags.extend(["--env", f"ENGINE_MOVE_OVERHEAD_MS={settings['move_overhead_ms']}"])
    missing = subprocess.run(
        ["docker", "run", "--rm", *flags, image_id],
        capture_output=True,
        text=True,
        timeout=STARTUP_SECONDS,
    )
    if missing.returncode == 0 or MISSING_SECRET not in missing.stderr:
        raise ValueError("An absent Development secret must prevent offline startup")
    fixture = ["--env", "LICHESS_TOKEN=offline-smoke-fixture"]
    start = ["docker", "run", "-d", "--restart", "no", *flags, *fixture, image_id]
    container = command(*start).strip()
    try:
        wait_ready(container)
        smoke = ["docker", "exec", container, "python", "/opt/beacon_bot.py", "smoke"]
        evidence = json.loads(command(*smoke, timeout=SMOKE_SECONDS))
        [observed] = json.loads(command("docker", "inspect", container))
        if (
            observed["State"]["Running"] is not True
            or observed["RestartCount"] != 0
            or observed["Image"] != image_id
            or observed["HostConfig"]["NetworkMode"] != "none"
        ):
            raise ValueError("Offline service lost health, digest or network isolation")
        return evidence
    finally:
        command("docker", "rm", "-f", container, timeout=CLEANUP_SECONDS)


def verify_evidence(evidence, lock, settings):
    """Match the smoke report to the source lock, effective options and completed PGN."""
    if any(
        evidence[key] is not True for key in ("uciok", "readyok", "config_valid", "secret_resolved")
    ):
        raise ValueError("Incomplete offline startup evidence")
    options = evidence["uci_options"]
    if (
        evidence["engine_version"] != lock["engine_version"]
        or evidence["executable_sha256"] != lock["executable_sha256"]
        or evidence["effective_weights_sha256"] != lock["weights_sha256"]
        or evidence["net_id"] != lock["net_id"]
        or evidence["template_sha256"] != sha((ROOT / "config.yml").read_bytes())
        or options["Hash"] != settings["hash_mb"]
        or options["Move Overhead"] != settings["move_overhead_ms"]
    ):
        raise ValueError("Unexpected engine, weights or configuration")
    game = evidence["self_game"]
    if (
        type(game["moves"]) is not int
        or game["moves"] < 2
        or game["result"] not in RESULTS
        or not game["termination"]
        or game["pgn_sha256"] != sha(game["pgn"].encode())
    ):
        raise ValueError("Incomplete or inconsistent self-game evidence")


def smoke(image, digest):
    """Bind the offline results to the image JAWS built and will publish."""
    positive_ints(
        command_seconds=COMMAND_SECONDS,
        startup_seconds=STARTUP_SECONDS,
        smoke_seconds=SMOKE_SECONDS,
        poll_ms=POLL_MS,
        log_seconds=LOG_SECONDS,
        cleanup_seconds=CLEANUP_SECONDS,
    )
    if not DIGEST.fullmatch(digest):
        raise ValueError("Invalid image digest")
    settings = engine_settings()
    lock = load_lock()
    image_id = command("docker", "image", "inspect", image, "--format", "{{.Id}}").strip()
    evidence = run_smoke(image_id, settings)
    verify_evidence(evidence, lock, settings)
    return {
        **evidence,
        "schema_version": 2,
        "scope": "build_runner_offline_smoke",
        "image_digest": digest,
        "network_mode": "none",
        "restart_count": 0,
        "missing_secret_rejected": True,
        "engine_settings": settings,
        "weights_lock": lock,
    }


def main():
    """Smoke test JAWS_IMAGE and write JAWS_EVIDENCE only after a successful run."""
    try:
        image, digest = os.environ["JAWS_IMAGE"], os.environ["JAWS_IMAGE_DIGEST"]
        evidence = smoke(image, digest)
    except KeyError as exc:
        sys.exit(f"Run inside the JAWS release workflow; {exc} is not set")
    except subprocess.CalledProcessError as exc:
        message = exc.stderr or exc.stdout or str(exc)
        if isinstance(message, bytes):
            message = message.decode(errors="replace")
        sys.exit(message.strip())
    target = os.environ.get("JAWS_EVIDENCE")
    if target:
        Path(target).write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
