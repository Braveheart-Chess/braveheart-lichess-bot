"""Verify OCI, Docker and offline evidence checks with synthetic local inputs."""

import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

import verify_image as verify
from acceptance import load_lock
from build import ROOT, engine_settings
from runtime import MISSING_SECRET, READY, sha


class ImageTests(unittest.TestCase):
    """Simulate image transfer without credentials or a running Docker daemon."""

    def test_manifest(self):
        """Reject a damaged index and a different loaded config, even with the right tag."""
        config = b'{"architecture":"amd64"}'
        child = json.dumps({"config": {"digest": sha(config)}}).encode()
        index = json.dumps(
            {
                "manifests": [
                    {"digest": sha(child), "platform": {"architecture": "amd64", "os": "linux"}}
                ]
            }
        ).encode()
        with tempfile.TemporaryDirectory() as tmp, patch.object(verify, "command") as run:
            path = Path(tmp) / "image.oci.tar"
            with tarfile.open(path, "w") as archive:
                for name, data in [
                    ("index.json", index),
                    ("blobs/sha256/" + sha(child)[7:], child),
                ]:
                    member = tarfile.TarInfo(name)
                    member.size = len(data)
                    archive.addfile(member, io.BytesIO(data))
            with self.assertRaisesRegex(ValueError, "packaged bytes"):
                verify.load_image(path, sha(b"other"))
            run.assert_not_called()
            run.side_effect = ["", b"other"]
            with self.assertRaisesRegex(ValueError, "Loaded image config"):
                verify.load_image(path, sha(index))
            run.side_effect = ["", config, "daemon-id"]
            self.assertEqual(
                verify.load_image(path, sha(index)), ("daemon-id", sha(child), sha(config))
            )

    def test_container(self):
        """Require a specific startup failure, no network, no restarts and cleanup."""
        observed = {
            "State": {"Running": True},
            "Image": "daemon-id",
            "HostConfig": {"NetworkMode": "none"},
            "RestartCount": 0,
        }
        with patch.object(subprocess, "run") as missing, patch.object(verify, "command") as run:
            missing.return_value = subprocess.CompletedProcess([], 1, stderr="unrelated")
            with self.assertRaisesRegex(ValueError, "absent"):
                verify.run_smoke("daemon-id", engine_settings())
            run.assert_not_called()
            missing.return_value = subprocess.CompletedProcess([], 1, stderr=MISSING_SECRET)
            for change in (
                {"Image": "wrong"},
                {"RestartCount": 1},
                {"HostConfig": {"NetworkMode": "bridge"}},
                {"State": {"Running": False}},
            ):
                run.side_effect = ["container", READY, "{}", json.dumps([observed | change]), ""]
                with self.assertRaisesRegex(ValueError, "isolation"):
                    verify.run_smoke("daemon-id", engine_settings())
                self.assertEqual(
                    run.call_args,
                    call("docker", "rm", "-f", "container", timeout=verify.CLEANUP_SECONDS),
                )
            start = run.call_args_list[0].args
            for flag, value in (("--network", "none"), ("--pull", "never"), ("--restart", "no")):
                self.assertEqual(start[start.index(flag) + 1], value)
            self.assertIn("LICHESS_ENABLED=false", start)

    def test_evidence(self):
        """Reject a mismatched release, loaded weights, engine settings or game."""
        lock = load_lock()
        settings = engine_settings()
        game = {
            "moves": 7,
            "result": "1-0",
            "termination": "checkmate",
            "pgn": "game",
            "pgn_sha256": sha(b"game"),
        }
        report = dict(
            uciok=True,
            readyok=True,
            config_valid=True,
            secret_resolved=True,
            engine_version=lock["engine_version"],
            executable_sha256=lock["executable_sha256"],
            effective_weights_sha256=lock["weights_sha256"],
            net_id=lock["net_id"],
            template_sha256=sha((ROOT / "config.yml").read_bytes()),
            self_game=game,
            uci_options={
                "Hash": settings["hash_mb"],
                "Move Overhead": settings["move_overhead_ms"],
            },
        )
        verify.verify_evidence(report, lock, settings)
        for change in (
            {"readyok": 1},
            {"secret_resolved": False},
            {"engine_version": "latest"},
            {"effective_weights_sha256": sha(b"wrong")},
            {"uci_options": {"Hash": -1}},
            {"self_game": game | {"pgn": "tampered"}},
            {"self_game": game | {"result": "*"}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify.verify_evidence(report | change, lock, settings)

    def test_build_inputs(self):
        """Stop before Docker on absent or inconsistent build metadata."""
        with tempfile.TemporaryDirectory() as tmp, patch.object(verify, "load_image") as load:
            path = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                verify.smoke(path)
            (path / "inputs.json").write_text('{"weights_lock":{}}')
            with self.assertRaisesRegex(ValueError, "Build inputs"):
                verify.smoke(path)
            load.assert_not_called()
