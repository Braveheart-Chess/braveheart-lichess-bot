"""Test offline startup, UCI acknowledgement and a legal self-game with no network."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import chess

from acceptance import load_lock
from runtime import sha

with patch.dict(sys.modules, entrypoint=MagicMock()):
    import bot


class BotTests(unittest.TestCase):
    """Isolate the container entrypoint and engines from the workstation."""

    def test_build_check_needs_no_environment(self):
        """Run offline with an inert token, whatever the environment says."""
        env = {"JAWS_CHECK": "build", "ENGINE_VERSION": "v1.2.3", "LICHESS_TOKEN": "real"}
        seen = {}

        def config():
            seen.update(os.environ)
            raise ValueError("stop before the engine")

        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(sys, "argv", ["bot.py", "smoke"]),
            patch.object(bot, "offline_config", config),
            patch.object(bot.entrypoint, "main") as live,
            self.assertRaisesRegex(ValueError, "stop before"),
        ):
            bot.main()
        live.assert_not_called()
        self.assertEqual(seen["LICHESS_ENABLED"], "false")
        self.assertEqual(seen["LICHESS_TOKEN"], "build-check-fixture")

    def test_mode(self):
        """Only ordinary live startup may delegate to the original draining process."""
        with patch.object(bot.entrypoint, "main") as live, patch.dict(os.environ, {}, clear=True):
            with patch.object(sys, "argv", ["bot.py"]):
                bot.main()
            live.assert_called_once_with()
            with patch.object(sys, "argv", ["bot.py", "smoke"]):
                with self.assertRaisesRegex(ValueError, "LICHESS_ENABLED"):
                    bot.main()
                os.environ["LICHESS_ENABLED"] = "false"
                with self.assertRaisesRegex(ValueError, "stage secret"):
                    bot.main()
                with (
                    patch.object(bot, "SEARCH_DEPTH_PLIES", 0),
                    self.assertRaisesRegex(ValueError, "depth"),
                ):
                    bot.main()
            live.assert_called_once_with()

    def test_direct_engine(self):
        """Reject interpreters, config substitutions and binaries outside the image."""
        with tempfile.TemporaryDirectory() as tmp, patch.object(bot, "entrypoint") as entry:
            root = Path(tmp).resolve()
            entry.ENGINE_DIR = root / "engine"
            entry.ENGINE_DIR.mkdir()
            (entry.ENGINE_DIR / "bot").touch()
            entry.TEMPLATE_PATH = root / "config.yml"
            entry.TEMPLATE_PATH.write_text("{}")
            parsed = SimpleNamespace(
                protocol="uci",
                interpreter=None,
                engine_options={},
                dir=entry.ENGINE_DIR,
                name="bot",
                working_dir=tmp,
                uci_options={"Hash": 128},
            )
            config = MagicMock()
            config.load_config.return_value.engine = parsed
            with (
                patch.dict(sys.modules, {"lib.config": config}),
                patch.object(sys, "path", sys.path.copy()),
                patch.dict(os.environ, LICHESS_TOKEN="fixture", ENGINE_BINARY="bot"),
            ):
                self.assertEqual(bot.offline_config()[0], entry.ENGINE_DIR / "bot")
                self.assertNotEqual(
                    entry.render_config.call_args.args[1]["LICHESS_TOKEN"], "fixture"
                )
                parsed.interpreter = "python"
                with self.assertRaisesRegex(ValueError, "direct UCI"):
                    bot.offline_config()
                parsed.interpreter = None
                parsed.name = "../config.yml"
                with self.assertRaisesRegex(ValueError, "differs"):
                    bot.offline_config()
                os.environ["ENGINE_BINARY"] = "../config.yml"
                with self.assertRaisesRegex(ValueError, "outside"):
                    bot.offline_config()

    def test_loaded_weights(self):
        """Require the exact embedded net acknowledgement and both UCI replies."""
        lock = load_lock()
        with (
            patch.object(bot, "run_engine") as run,
            patch.object(bot, "check_binary"),
            patch.object(bot, "WEIGHTS_LOCK", Path(__file__).resolve().parents[1] / "weights.json"),
            patch.dict(os.environ, ENGINE_VERSION=lock["engine_version"]),
        ):
            run.return_value = ["uciok"]
            with self.assertRaisesRegex(ValueError, "readiness"):
                bot.handshake("bin", ".")
            run.return_value = ["uciok", "readyok"]
            with self.assertRaisesRegex(ValueError, "confirm"):
                bot.engine_evidence(MagicMock(), ".", {})
            with self.assertRaisesRegex(ValueError, "overrides"):
                bot.engine_evidence(MagicMock(), ".", {"EvalFile": "external"})
            run.return_value.append(f"info string EvalFile {lock['net_id']}: the embedded net")
            bot.entrypoint.TEMPLATE_PATH.read_bytes.return_value = b"config"
            evidence = bot.engine_evidence(MagicMock(), ".", {})
            self.assertEqual(evidence["effective_weights_sha256"], lock["weights_sha256"])

    def test_game(self):
        """Check a known mate and reject illegal moves or an unfinished game."""
        moves = ["c5d5", "a8a7", "b1b5", "a7a8", "d5c6", "a8a7", "b5b7"]
        with patch.object(bot.chess.engine.SimpleEngine, "popen_uci") as start:
            play = start.return_value.__enter__.return_value.play
            play.side_effect = [SimpleNamespace(move=chess.Move.from_uci(move)) for move in moves]
            game = bot.self_game("bin", ".", {})
            self.assertEqual(game["termination"], "checkmate")
            self.assertEqual(game["pgn_sha256"], sha(game["pgn"].encode()))
            play.side_effect = [SimpleNamespace(move=None)]
            with self.assertRaisesRegex(ValueError, "illegal"):
                bot.self_game("bin", ".", {})
            play.side_effect = [
                SimpleNamespace(move=chess.Move.from_uci(move)) for move in moves[:2]
            ]
            with (
                patch.object(bot, "MAX_GAME_PLIES", 2),
                self.assertRaisesRegex(ValueError, "terminal"),
            ):
                bot.self_game("bin", ".", {})
