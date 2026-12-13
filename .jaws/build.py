"""Fetch the reviewed engine release into the image build stage."""

import argparse
import hashlib
import tarfile
import urllib.request
from pathlib import Path

from acceptance import load_lock
from runtime import check_binary

JAWS = Path(__file__).resolve().parent
ROOT = JAWS.parent
ENGINE_REPO = "Braveheart-Chess/braveheart"
BINARY = "braveheart"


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
    lock = load_lock()
    source = release_asset(args.download_dir, lock["engine_version"])
    extract_engine(source, lock, args.engine_dir)


if __name__ == "__main__":
    main()
