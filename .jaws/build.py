"""Fetch the reviewed engine release into the image build stage."""

import argparse
import hashlib
import tarfile
import urllib.request
from pathlib import Path

from acceptance import load_lock
from runtime import check_binary, positive_ints

# Offline smoke settings applied by verify_image.py.
ENGINE_SETTINGS = {"hash_mb": 256, "move_overhead_ms": 500}

JAWS = Path(__file__).resolve().parent
ROOT = JAWS.parent
ENGINE_REPO = "Braveheart-Chess/braveheart"
BINARY = "braveheart"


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
    base = f"https://github.com/{ENGINE_REPO}/releases/download/{version}/"
    for path in (source, checksum):
        if not path.is_file():
            urllib.request.urlretrieve(base + path.name, path)
    with source.open("rb") as archive:
        actual = hashlib.file_digest(archive, "sha256").hexdigest()
    if checksum.read_text().split()[:1] != [actual]:
        raise ValueError("Published engine checksum did not match")
    return source


def extract_engine(source, lock, target):
    """Write the one reviewed executable after matching its bytes and embedded net."""
    with tarfile.open(source, "r:gz") as tar:
        [binary] = [
            member for member in tar if member.isfile() and Path(member.name).name == BINARY
        ]
        blob = tar.extractfile(binary).read()
    check_binary(blob, lock)
    target.mkdir(parents=True, exist_ok=True)
    (target / BINARY).write_bytes(blob)
    (target / BINARY).chmod(0o755)


def main():
    """Fetch, verify and stage the pinned engine for the Dockerfile."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("download_dir", type=Path)
    parser.add_argument("engine_dir", type=Path)
    args = parser.parse_args()
    engine_settings()
    lock = load_lock()
    source = release_asset(args.download_dir, lock["engine_version"])
    extract_engine(source, lock, args.engine_dir)


if __name__ == "__main__":
    main()
