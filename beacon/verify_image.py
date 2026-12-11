"""Run the exported image's offline mode with all container networking disabled."""

import argparse
import hashlib
import json
import subprocess
import tarfile
import time
from pathlib import Path


READY = "Braveheart offline service ready"


def command(*args, timeout=120, text=True):
    return subprocess.run(args, check=True, capture_output=True, text=text, timeout=timeout).stdout


def manifest(archive, digest):
    if not digest.startswith("sha256:") or len(digest) != 71:
        raise ValueError("Invalid OCI digest")
    path = digest.replace("sha256:", "blobs/sha256/", 1)
    data = archive.extractfile(path if path in archive.getnames() else "index.json").read()
    actual = "sha256:" + hashlib.sha256(data).hexdigest()
    if actual != digest:
        raise ValueError("OCI digest differs from the packaged bytes")
    return json.loads(data)


def smoke(output):
    metadata = json.loads((output / "build.json").read_text())
    inputs = json.loads((output / "inputs.json").read_text())
    digest = metadata["containerimage.digest"]
    archive_path = output / "image.oci.tar"
    with tarfile.open(archive_path) as archive:
        root = manifest(archive, digest)
        [selected] = [item for item in root["manifests"]
                      if item.get("platform") == {"architecture": "amd64", "os": "linux"}]
        child = manifest(archive, selected["digest"])
    config_id = child["config"]["digest"]
    tag = "braveheart-offline-smoke:" + digest.split(":")[1]
    command("skopeo", "copy", "--override-os", "linux", "--override-arch", "amd64",
            f"oci-archive:{archive_path}", f"docker-daemon:{tag}")
    loaded_config = command("skopeo", "inspect", "--raw", "--config", f"docker-daemon:{tag}", text=False)
    if "sha256:" + hashlib.sha256(loaded_config).hexdigest() != config_id:
        raise ValueError("Loaded image config does not match the selected OCI manifest")
    # Docker's containerd store can identify the loaded image by its manifest.
    # Use the daemon's own identifier to launch and identify the tested container.
    image_id = command("docker", "image", "inspect", tag, "--format", "{{.Id}}").strip()
    settings = inputs["engine_settings"]
    flags = ("--pull", "never", "--network", "none", "--platform", "linux/amd64",
             "--tmpfs", "/tmp:rw,mode=1777,size=64m",
             "--env", "LICHESS_ENABLED=false", "--env", f"ENGINE_HASH_MB={settings['hash_mb']}",
             "--env", f"ENGINE_MOVE_OVERHEAD_MS={settings['move_overhead_ms']}")
    missing_secret = subprocess.run(["docker", "run", "--rm", *flags, image_id], capture_output=True,
                                    text=True, timeout=30)
    if missing_secret.returncode == 0 or "required stage secret did not resolve" not in missing_secret.stderr:
        raise ValueError("An absent Development secret must prevent offline startup")
    container = command("docker", "run", "-d", "--restart", "no", *flags, "--env",
                        "LICHESS_TOKEN=offline-smoke-fixture", image_id).strip()
    try:
        deadline = time.monotonic() + 30
        while READY not in command("docker", "logs", container, timeout=10).splitlines():
            if command("docker", "inspect", "--format", "{{.State.Running}}", container).strip() != "true":
                logs = subprocess.run(["docker", "logs", container], check=True, capture_output=True, text=True)
                raise ValueError("Offline service exited: " + logs.stderr.strip())
            if time.monotonic() >= deadline:
                raise ValueError("Offline readiness timed out")
            time.sleep(0.25)
        evidence = json.loads(command("docker", "exec", container, "python", "/opt/beacon_bot.py", "smoke",
                                      timeout=90))
        [observed] = json.loads(command("docker", "inspect", container))
        if (not observed["State"]["Running"] or observed["RestartCount"] != 0
                or observed["Image"] != image_id or observed["HostConfig"]["NetworkMode"] != "none"):
            raise ValueError("Offline service lost health, digest or network isolation")
    finally:
        command("docker", "rm", "-f", container, timeout=20)
    return {
        "schema_version": 1, "scope": "build_runner_offline_smoke",
        "image_digest": digest, "platform_manifest": selected["digest"],
        "config_digest": config_id, "network_mode": "none", "restart_count": 0,
        "missing_secret_rejected": True, "build": inputs, **evidence,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        evidence = smoke(args.output)
    except subprocess.CalledProcessError as exc:
        message = exc.stderr or exc.stdout or str(exc)
        if isinstance(message, bytes):
            message = message.decode(errors="replace")
        parser.exit(1, message.strip() + "\n")
    target = args.output / "evidence.json"
    target.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    print(target)


if __name__ == "__main__":
    main()
