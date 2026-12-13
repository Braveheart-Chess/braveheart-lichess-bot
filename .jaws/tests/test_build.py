"""Exercise repository discovery, engine verification and isolated Docker staging."""

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

import acceptance
import build
from runtime import sha


class BuildTests(unittest.TestCase):
    """Use a synthetic Linux archive and an isolated repository outside the working tree."""

    def setUp(self):
        """Create the smallest release pair that exercises embedded byte verification."""
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.context = self.root / "context"
        self.lock = acceptance.load_lock()
        self.version = self.lock["engine_version"]
        self.source = self.root / f"braveheart-{self.version}-x86_64-unknown-linux-gnu.tar.gz"
        blob = b"bin-net"
        self.lock.update(
            executable_sha256=sha(blob), offset=4, length=3, weights_sha256=sha(b"net")
        )
        with tarfile.open(self.source, "w:gz") as archive:
            member = tarfile.TarInfo("release/braveheart")
            member.size = len(blob)
            archive.addfile(member, io.BytesIO(blob))
        self.checksum = Path(str(self.source) + ".sha256")
        self.checksum.write_text(sha(self.source.read_bytes()).removeprefix("sha256:"))
        (self.root / "Dockerfile").write_text(f"STOPSIGNAL SIGINT\n{build.ENTRYPOINT}\n")
        (self.root / "entrypoint.py").write_text("# fixture")

    def test_default_lock_missing(self):
        """Fail before network access from an unrelated directory, even with a decoy lock."""
        jaws = self.root / ".jaws"
        jaws.mkdir()
        for name in ("acceptance.py", "build.py", "runtime.py"):
            shutil.copy(build.JAWS / name, jaws)
        shutil.copy(build.ROOT / "run.sh", self.root)
        shutil.copy(acceptance.LOCK, self.root)
        for command in (
            [self.root / "run.sh", "--check"],
            [sys.executable, jaws / "build.py", ".", ".", "out"],
        ):
            result = subprocess.run(
                command,
                cwd=jaws,
                env={"PATH": os.environ["PATH"]},
                capture_output=True,
                text=True,
                timeout=5,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(".jaws/weights.json", result.stderr)
        (jaws / "weights.json").write_text(json.dumps(self.lock | {"engine_version": "latest"}))
        result = subprocess.run(
            [self.root / "run.sh", "--check"],
            cwd=jaws,
            env={"PATH": os.environ["PATH"]},
            capture_output=True,
            text=True,
            timeout=5,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("published engine tag", result.stderr)
        self.assertFalse((self.root / ".lichess-bot").exists())

    def test_invalid_lock(self):
        """Reject mutable versions, invalid digests and ambiguous net selections."""
        path = self.root / "weights.json"
        with patch.object(acceptance, "LOCK", path):
            for change in (
                {"engine_version": "latest"},
                {"offset": -1},
                {"length": True},
                {"net_id": "net\nquit"},
                {"executable_sha256": "bad"},
            ):
                path.write_text(json.dumps(self.lock | change))
                with self.subTest(change=change), self.assertRaises(ValueError):
                    acceptance.load_lock()

    def test_invalid_settings(self):
        """Reject out-of-range UCI settings before downloading or launching."""
        for change in (
            {"hash_mb": False},
            {"hash_mb": 4097},
            {"move_overhead_ms": -1},
            {"move_overhead_ms": 5001},
        ):
            with patch.dict(build.ENGINE_SETTINGS, change), self.assertRaises(ValueError):
                build.engine_settings()

    def test_release_checksum(self):
        """Require a nonempty matching sidecar even on a cache hit."""
        self.assertEqual(build.release_asset(self.root, self.version)[0], self.source)
        for bad in ("", "0" * 64):
            self.checksum.write_text(bad)
            with self.assertRaisesRegex(ValueError, "checksum"):
                build.release_asset(self.root, self.version)

    def test_workflow_inputs_and_transfer(self):
        """Check hidden changes on PRs and transfer only the verified outputs."""
        workflow = build.ROOT / ".github/workflows/beacon-development.yml"
        spec = yaml.load(workflow.read_text(), Loader=yaml.BaseLoader)
        self.assertIn(".jaws/**", spec["on"]["pull_request"]["paths"])
        steps = spec["jobs"]["build"]["steps"]
        [archive] = [step["with"] for step in steps if step.get("id") == "archive"]
        self.assertEqual(
            archive["path"].splitlines(),
            [
                "${{ runner.temp }}/braveheart-candidate/image.oci.tar",
                "${{ runner.temp }}/braveheart-candidate/evidence.json",
            ],
        )

    def test_context(self):
        """Check the exact Docker inputs, unchanged lock bytes and live drain signal."""
        lock = self.root / "weights.json"
        lock.write_text(json.dumps(self.lock))
        with patch.object(build, "LOCK", lock):
            build.prepare_context(self.root, self.context, self.source, self.lock)
        self.assertEqual(
            {str(p.relative_to(self.context)) for p in self.context.rglob("*") if p.is_file()},
            {
                "Dockerfile",
                "config.yml",
                "entrypoint.py",
                "beacon_bot.py",
                "runtime.py",
                "braveheart-weights.json",
                "engine/braveheart",
            },
        )
        self.assertEqual((self.context / "braveheart-weights.json").read_bytes(), lock.read_bytes())
        self.assertEqual(
            (self.context / "Dockerfile").read_text(), f"STOPSIGNAL SIGINT\n{build.WRAPPER}\n"
        )

    def test_context_drift(self):
        """Hold changed executable, truncated net, missing template and broken drain."""
        for change in (
            {"executable_sha256": sha(b"bad")},
            {"length": 4},
            {"weights_sha256": sha(b"bad")},
        ):
            with self.assertRaises(ValueError):
                build.prepare_context(self.root, self.context, self.source, self.lock | change)
        dockerfile = self.root / "Dockerfile"
        dockerfile.write_text(build.ENTRYPOINT)
        with self.assertRaisesRegex(ValueError, "SIGINT"):
            build.prepare_context(self.root, self.context, self.source, self.lock)
        dockerfile.unlink()
        with self.assertRaises(FileNotFoundError):
            build.prepare_context(self.root, self.context, self.source, self.lock)
