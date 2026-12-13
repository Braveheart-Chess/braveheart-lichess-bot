"""Run the bot normally or qualify its packaged engine without Lichess access."""

import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import chess
import chess.engine
import chess.pgn
import entrypoint
import yaml

from runtime import MISSING_SECRET, READY, check_binary, positive_ints, sha

# Offline smoke limits. Depth is measured in plies, as is the game cap.
UCI_TIMEOUT_SECONDS = 10
SEARCH_DEPTH_PLIES = 10
MAX_GAME_PLIES = 40
POSITION = "k7/8/8/2K5/8/8/8/1Q6 w - - 0 1"
WEIGHTS_LOCK = Path("/opt/braveheart-weights.json")


def offline_config():
    """Validate the rendered bot configuration with an inert token and direct UCI."""
    if not os.environ.get("LICHESS_TOKEN"):
        raise ValueError(MISSING_SECRET)
    sys.path.insert(0, "/opt/lichess-bot")
    from lib.config import load_config

    template = yaml.safe_load(entrypoint.TEMPLATE_PATH.read_text())
    env = dict(os.environ, LICHESS_TOKEN="offline-config-validation-only")
    binary = (entrypoint.ENGINE_DIR / env["ENGINE_BINARY"]).resolve(strict=True)
    if binary.parent != entrypoint.ENGINE_DIR:
        raise ValueError("The engine is outside the image engine directory")
    options = entrypoint.engine_options(binary, timeout=UCI_TIMEOUT_SECONDS)
    config = entrypoint.render_config(template, env, options)
    with tempfile.TemporaryDirectory() as workdir:
        path = Path(workdir) / "config.yml"
        entrypoint.write_yaml(path, config)
        parsed = load_config(str(path)).engine
    if parsed.protocol != "uci" or parsed.interpreter or parsed.engine_options:
        raise ValueError("Offline smoke requires the packaged engine to use direct UCI")
    if Path(parsed.dir, parsed.name).resolve(strict=True) != binary:
        raise ValueError("The configured engine differs from the packaged engine")
    return binary, parsed.working_dir, dict(parsed.uci_options.items())


def run_engine(binary, cwd, commands):
    """Run a bounded UCI exchange in the configured engine working directory."""
    result = subprocess.run(
        [str(binary)],
        cwd=cwd,
        input=commands,
        capture_output=True,
        text=True,
        timeout=UCI_TIMEOUT_SECONDS,
        check=True,
    )
    return result.stdout.splitlines()


def handshake(binary, cwd):
    """Require both protocol initialization and readiness before signaling startup."""
    lines = run_engine(binary, cwd, "uci\nisready\nquit\n")
    if "uciok" not in lines or "readyok" not in lines:
        raise ValueError("The packaged engine did not acknowledge UCI readiness")


def engine_evidence(binary, cwd, options):
    """Verify the binary, embedded net and explicit UCI acknowledgement of that net."""
    lock = json.loads(WEIGHTS_LOCK.read_text())
    if os.environ["ENGINE_VERSION"] != lock["engine_version"]:
        raise ValueError("The weights lock must match the packaged engine release")
    check_binary(binary.read_bytes(), lock)
    net = lock["net_id"]
    if options.get("EvalFile") not in (None, "", "<default>", "<empty>", net):
        raise ValueError("The bot configuration overrides the reviewed embedded weights")
    lines = run_engine(binary, cwd, f"uci\nsetoption name EvalFile value {net}\nisready\nquit\n")
    if (
        "uciok" not in lines
        or f"info string EvalFile {net}: the embedded net" not in lines
        or "readyok" not in lines
    ):
        raise ValueError("The engine did not confirm the reviewed embedded weights")
    return {
        "engine_version": lock["engine_version"],
        "executable_sha256": lock["executable_sha256"],
        "effective_weights_sha256": lock["weights_sha256"],
        "net_id": net,
        "template_sha256": sha(entrypoint.TEMPLATE_PATH.read_bytes()),
        "uci_options": options,
    }


def self_game(binary, cwd, options):
    """Play both sides to a legal terminal result and hash the resulting PGN."""
    board = chess.Board(POSITION)
    if not board.is_valid() or board.is_game_over():
        raise ValueError("Expected a playable offline position")
    game = chess.pgn.Game()
    game.setup(board)
    game.headers["Event"] = "Braveheart offline smoke"
    node = game
    with (
        chess.engine.SimpleEngine.popen_uci(
            str(binary), cwd=cwd, timeout=UCI_TIMEOUT_SECONDS
        ) as white,
        chess.engine.SimpleEngine.popen_uci(
            str(binary), cwd=cwd, timeout=UCI_TIMEOUT_SECONDS
        ) as black,
    ):
        for engine in (white, black):
            engine.configure(options)
            engine.ping()
        for _ in range(MAX_GAME_PLIES):
            if board.is_game_over():
                break
            engine = white if board.turn == chess.WHITE else black
            move = engine.play(board, chess.engine.Limit(depth=SEARCH_DEPTH_PLIES), game=game).move
            if move not in board.legal_moves:
                raise ValueError("The packaged engine produced an illegal move")
            board.push(move)
            node = node.add_variation(move)
    outcome = board.outcome()
    if outcome is None or len(board.move_stack) < 2:
        raise ValueError("The offline self-game did not reach a terminal result")
    game.headers["Result"] = outcome.result()
    pgn = str(game) + "\n"
    return {
        "moves": len(board.move_stack),
        "result": outcome.result(),
        "termination": outcome.termination.name.lower(),
        "pgn_sha256": sha(pgn.encode()),
        "pgn": pgn,
    }


def main():
    """Delegate live play and draining to the pinned entrypoint or run offline."""
    if "ENGINE_VERSION" not in os.environ and WEIGHTS_LOCK.is_file():
        os.environ["ENGINE_VERSION"] = json.loads(WEIGHTS_LOCK.read_text())["engine_version"]
    if os.environ.get("JAWS_CHECK") == "build":
        # The build check has no host configuration and no stage secret.
        os.environ.update(LICHESS_ENABLED="false", LICHESS_TOKEN="build-check-fixture")
    if os.environ.get("JAWS_CHECK") == "build":
        raise ValueError("trial failure ::error::x")
    mode = os.environ.get("LICHESS_ENABLED", "true")
    if mode == "true" and len(sys.argv) == 1:
        entrypoint.main()
        return
    if mode != "false" or sys.argv[1:] not in ([], ["smoke"]):
        raise ValueError("Offline smoke requires LICHESS_ENABLED=false")
    positive_ints(
        uci_timeout_seconds=UCI_TIMEOUT_SECONDS,
        search_depth_plies=SEARCH_DEPTH_PLIES,
        max_game_plies=MAX_GAME_PLIES,
    )
    if MAX_GAME_PLIES < 2:
        raise ValueError("Both sides must play")
    binary, cwd, options = offline_config()
    handshake(binary, cwd)
    if sys.argv[1:] == ["smoke"]:
        print(
            json.dumps(
                {
                    "uciok": True,
                    "readyok": True,
                    "config_valid": True,
                    "secret_resolved": True,
                    **engine_evidence(binary, cwd, options),
                    "self_game": self_game(binary, cwd, options),
                },
                sort_keys=True,
            )
        )
        return
    print(READY, flush=True)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    signal.pause()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
    except (
        OSError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
        chess.engine.EngineError,
    ) as exc:
        sys.exit(f"Braveheart bot startup or verification failed ({type(exc).__name__}): {exc}")
