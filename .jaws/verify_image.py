"""Verify the exported Linux image with all container networking disabled."""

import argparse
import json
import subprocess
import tarfile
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


def manifest(archive, digest):
    """Resolve a content-addressed OCI document and verify its raw bytes."""
    if not DIGEST.fullmatch(digest):
        raise ValueError("Invalid OCI digest")
    path = digest.replace("sha256:", "blobs/sha256/", 1)
    data = archive.extractfile(path if path in archive.getnames() else "index.json").read()
    if sha(data) != digest:
        raise ValueError("OCI digest differs from the packaged bytes")
    return json.loads(data)


def load_image(path, digest):
    """Select exactly one Linux amd64 manifest and match its loaded config bytes."""
    with tarfile.open(path) as archive:
        root = manifest(archive, digest)
        [selected] = [
            item
            for item in root["manifests"]
            if item.get("platform") == {"architecture": "amd64", "os": "linux"}
        ]
        child = manifest(archive, selected["digest"])
    config_id = child["config"]["digest"]
    tag = "braveheart-offline-smoke:" + digest.split(":")[1]
    command(
        "skopeo",
        "copy",
        "--override-os",
        "linux",
        "--override-arch",
        "amd64",
        f"oci-archive:{path}",
        f"docker-daemon:{tag}",
    )
    loaded_config = command(
        "skopeo", "inspect", "--raw", "--config", f"docker-daemon:{tag}", text=False
    )
    if sha(loaded_config) != config_id:
        raise ValueError("Loaded image config does not match the selected OCI manifest")
    # Docker's containerd store can identify the loaded image by its manifest.
    image_id = command("docker", "image", "inspect", tag, "--format", "{{.Id}}").strip()
    return image_id, selected["digest"], config_id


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


def smoke(output):
    """Bind build inputs and offline results to the exact exported image."""
    positive_ints(
        command_seconds=COMMAND_SECONDS,
        startup_seconds=STARTUP_SECONDS,
        smoke_seconds=SMOKE_SECONDS,
        poll_ms=POLL_MS,
        log_seconds=LOG_SECONDS,
        cleanup_seconds=CLEANUP_SECONDS,
    )
    settings = engine_settings()
    inputs = json.loads((output / "inputs.json").read_text())
    lock = load_lock()
    if (
        inputs["weights_lock"] != lock
        or inputs["engine_release"] != lock["engine_version"]
        or inputs["engine_settings"] != settings
    ):
        raise ValueError("Build inputs differ from this revision")
    digest = json.loads((output / "build.json").read_text())["containerimage.digest"]
    image_id, platform, config = load_image(output / "image.oci.tar", digest)
    evidence = run_smoke(image_id, settings)
    verify_evidence(evidence, lock, settings)
    return {
        **evidence,
        "schema_version": 1,
        "scope": "build_runner_offline_smoke",
        "image_digest": digest,
        "platform_manifest": platform,
        "config_digest": config,
        "network_mode": "none",
        "restart_count": 0,
        "missing_secret_rejected": True,
        "build": inputs,
    }


def main():
    """Write evidence only after a successful run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    target = args.output / "evidence.json"
    try:
        evidence = smoke(args.output)
    except subprocess.CalledProcessError as exc:
        message = exc.stderr or exc.stdout or str(exc)
        if isinstance(message, bytes):
            message = message.decode(errors="replace")
        parser.exit(1, message.strip() + "\n")
    target.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    print(target)


if __name__ == "__main__":
    main()
