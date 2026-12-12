"""Build one Linux/amd64 OCI archive from the bot's reviewed release inputs."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

from acceptance import LOCK, load_lock
from runtime import check_binary, positive_ints

# Offline smoke settings recorded in inputs.json and applied by verify_image.py.
ENGINE_SETTINGS = {"hash_mb": 256, "move_overhead_ms": 500}

JAWS = Path(__file__).resolve().parent
ROOT = JAWS.parent
ENGINE_REPO = "Braveheart-Chess/braveheart"
BOT_REPO = "Braveheart-Chess/braveheart-lichess-bot"
BINARY = "braveheart"
ENTRYPOINT = 'ENTRYPOINT ["python", "/opt/entrypoint.py"]'
WRAPPER = """COPY --chmod=0444 beacon_bot.py runtime.py braveheart-weights.json /opt/
ENTRYPOINT ["python", "/opt/beacon_bot.py"]"""


def engine_settings():
    """Validate the offline overrides against the published engine's UCI ranges."""
    memory = ENGINE_SETTINGS["hash_mb"]
    overhead = ENGINE_SETTINGS["move_overhead_ms"]
    positive_ints(hash_mb=memory)
    if memory > 4096 or type(overhead) is not int or not 0 <= overhead <= 5000:
        raise ValueError("Expected Hash 1–4096 MiB and Move Overhead 0–5000 ms")
    return ENGINE_SETTINGS


def release_asset(directory, version):
    """Download a missing release pair and check the archive against its sidecar."""
    source = directory / f"braveheart-{version}-x86_64-unknown-linux-gnu.tar.gz"
    checksum = directory / (source.name + ".sha256")
    directory.mkdir(parents=True, exist_ok=True)
    if not source.is_file() or not checksum.is_file():
        download = ["gh", "release", "download", version, "--repo", ENGINE_REPO, "--dir", directory]
        download.extend(["--clobber", "--pattern", source.name, "--pattern", checksum.name])
        subprocess.run(download, check=True)
    with source.open("rb") as archive:
        actual = hashlib.file_digest(archive, "sha256").hexdigest()
    if checksum.read_text().split()[:1] != [actual]:
        raise ValueError("Published engine checksum did not match")
    return source, "sha256:" + actual


def prepare_context(template, context, source, lock):
    """Stage only reviewed files and the one verified executable in a fresh directory.

    Args:
        template: Pinned template checkout containing Dockerfile and entrypoint.py.
        context: New directory for Docker Buildx.
        source: Checksummed Linux engine archive.
        lock: Expected executable and embedded weights.
    """
    dockerfile = (template / "Dockerfile").read_text()
    if (
        dockerfile.splitlines().count(ENTRYPOINT) != 1
        or "STOPSIGNAL SIGINT" not in dockerfile.splitlines()
    ):
        raise ValueError("Expected the pinned entrypoint and SIGINT drain signal")
    with tarfile.open(source, "r:gz") as tar:
        [binary] = [
            member for member in tar if member.isfile() and Path(member.name).name == BINARY
        ]
        blob = tar.extractfile(binary).read()
    check_binary(blob, lock)
    context.mkdir(parents=True)
    (context / "engine").mkdir()
    (context / "engine" / BINARY).write_bytes(blob)
    shutil.copyfile(ROOT / "config.yml", context / "config.yml")
    shutil.copyfile(template / "entrypoint.py", context / "entrypoint.py")
    shutil.copyfile(JAWS / "bot.py", context / "beacon_bot.py")
    shutil.copyfile(JAWS / "runtime.py", context / "runtime.py")
    shutil.copyfile(LOCK, context / "braveheart-weights.json")
    (context / "Dockerfile").write_text(dockerfile.replace(ENTRYPOINT, WRAPPER))


def export_image(output, version, commit):
    """Export an OCI archive with its source revision and Buildx digest metadata."""
    arguments = {
        "ENGINE_BINARY": BINARY,
        "ENGINE_VERSION": version,
        "VERSION": f"{version}-{commit[:12]}",
        "ENGINE_REPOSITORY": f"https://github.com/{ENGINE_REPO}",
        "SOURCE_REPOSITORY": f"https://github.com/{BOT_REPO}",
    }
    build = ["docker", "buildx", "build", "--platform", "linux/amd64", "--provenance=mode=min"]
    for key, value in arguments.items():
        build.extend(["--build-arg", f"{key}={value}"])
    build.extend(["--label", f"org.opencontainers.image.revision={commit}"])
    build.extend(["--tag", "braveheart-beacon:local", "--metadata-file", output / "build.json"])
    build.extend(["--output", f"type=oci,dest={output / 'image.oci.tar'}", output / "context"])
    subprocess.run(build, check=True)


def main():
    """Record the exact source, engine, settings and workflow run for verification."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template_dir", type=Path)
    parser.add_argument("download_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    settings = engine_settings()
    lock = load_lock()
    version = lock["engine_version"]
    source, checksum = release_asset(args.download_dir, version)
    prepare_context(args.template_dir, args.output_dir / "context", source, lock)
    commit = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip()
    export_image(args.output_dir, version, commit)
    record = {
        "source_commit": commit,
        "engine_release": version,
        "engine_asset": source.name,
        "engine_asset_sha256": checksum,
        "engine_settings": settings,
        "weights_lock": lock,
        "ci_run": os.environ.get("GITHUB_RUN_ID"),
    }
    (args.output_dir / "inputs.json").write_text(json.dumps(record, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
