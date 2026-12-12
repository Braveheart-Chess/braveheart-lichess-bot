"""Build one Linux/amd64 OCI archive using the engine pinned in weights.json."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
ENGINE_REPO = "Braveheart-Chess/braveheart"
BOT_REPO = "Braveheart-Chess/braveheart-lichess-bot"
BINARY = "braveheart"
ENGINE_SETTINGS = {"hash_mb": 256, "move_overhead_ms": 500}


def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template_dir", type=Path)
    parser.add_argument("download_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    lock = json.loads((ROOT / "beacon/weights.json").read_text())
    version = lock["engine_version"]
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", version):
        parser.error("Expected a published engine tag such as v0.54.0.")
    name = f"braveheart-{version}-x86_64-unknown-linux-gnu.tar.gz"
    checksum = name + ".sha256"
    source = args.download_dir / name
    args.download_dir.mkdir(parents=True, exist_ok=True)
    if not source.is_file() or not (args.download_dir / checksum).is_file():
        run("gh", "release", "download", version, "--repo", ENGINE_REPO,
            "--dir", str(args.download_dir), "--clobber", "--pattern", name, "--pattern", checksum)
    with source.open("rb") as archive:
        actual = hashlib.file_digest(archive, "sha256").hexdigest()
    listed_hash = (args.download_dir / checksum).read_text().split()[0]
    if actual != listed_hash:
        parser.error("Published engine checksum did not match.")
    context = args.output_dir / "context"
    context.mkdir(parents=True)
    engine = context / "engine"
    engine.mkdir()
    with tarfile.open(source, "r:gz") as tar:
        [binary] = [member for member in tar if member.isfile() and Path(member.name).name == BINARY]
        with tar.extractfile(binary) as asset, (engine / BINARY).open("wb") as data:
            shutil.copyfileobj(asset, data)
    shutil.copyfile(ROOT / "config.yml", context / "config.yml")
    shutil.copyfile(args.template_dir / "entrypoint.py", context / "entrypoint.py")
    shutil.copyfile(ROOT / "beacon/bot.py", context / "beacon_bot.py")
    shutil.copyfile(ROOT / "beacon/weights.json", context / "braveheart-weights.json")
    dockerfile = (args.template_dir / "Dockerfile").read_text()
    entrypoint = 'ENTRYPOINT ["python", "/opt/entrypoint.py"]'
    if dockerfile.count(entrypoint) != 1:
        parser.error("The pinned JAWS template no longer has the expected entrypoint.")
    offline_entrypoint = """COPY --chmod=0444 beacon_bot.py braveheart-weights.json /opt/
ENTRYPOINT ["python", "/opt/beacon_bot.py"]"""
    (context / "Dockerfile").write_text(dockerfile.replace(entrypoint, offline_entrypoint))
    commit = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    uri = f"https://github.com/{BOT_REPO}"
    run("docker", "buildx", "build", "--platform", "linux/amd64", "--provenance=mode=min",
        "--build-arg", f"ENGINE_BINARY={BINARY}", "--build-arg", f"ENGINE_VERSION={version}",
        "--build-arg", f"VERSION={version}-{commit[:12]}",
        "--build-arg", f"ENGINE_REPOSITORY=https://github.com/{ENGINE_REPO}",
        "--build-arg", f"SOURCE_REPOSITORY={uri}",
        "--label", f"org.opencontainers.image.revision={commit}", "--tag", "braveheart-beacon:local",
        "--metadata-file", str(args.output_dir / "build.json"),
        "--output", f"type=oci,dest={args.output_dir / 'image.oci.tar'}", str(context))
    record = {
        "source_commit": commit, "engine_release": version,
        "engine_asset": name, "engine_asset_sha256": "sha256:" + actual,
        "engine_settings": ENGINE_SETTINGS,
        "weights_lock": lock, "ci_run": os.environ.get("GITHUB_RUN_ID"),
    }
    (args.output_dir / "inputs.json").write_text(json.dumps(record, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
