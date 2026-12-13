"""Verify Docker and offline evidence checks with synthetic local inputs."""

import json
import subprocess
import unittest
from unittest.mock import call, patch

import verify_image as verify
from acceptance import load_lock
from build import ROOT, engine_settings
from runtime import MISSING_SECRET, READY, sha


class ImageTests(unittest.TestCase):
    """Simulate image transfer without credentials or a running Docker daemon."""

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

    def test_workflow_inputs(self):
        """Stop before Docker on a missing JAWS variable or an invalid digest."""
        with patch.object(verify, "command") as run, patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(SystemExit):
                verify.main()
            with self.assertRaisesRegex(ValueError, "digest"):
                verify.smoke("jaws-candidate:1", "latest")
            run.assert_not_called()
