"""Run the bot normally or qualify its packaged engine without Lichess access."""

import hashlib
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
import yaml

sys.path.insert(0, "/opt/lichess-bot")

import entrypoint
from lib.config import load_config


READY = "Braveheart offline service ready"
# White must promote and both sides must play. This bounded endgame is a smoke
# test of engine startup and move exchange, independent of playing strength.
POSITION = "8/P7/8/8/8/2K5/8/4k3 w - - 0 1"
WEIGHTS_LOCK = Path("/opt/braveheart-weights.json")
UCI_TIMEOUT = 10


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def offline_config():
    if not os.environ.get("LICHESS_TOKEN"):
        raise ValueError("The required stage secret did not resolve")
    template = yaml.safe_load(entrypoint.TEMPLATE_PATH.read_text())
    env = dict(os.environ, LICHESS_TOKEN="offline-config-validation-only")
    binary = entrypoint.ENGINE_DIR / env["ENGINE_BINARY"]
    options = entrypoint.engine_options(binary, timeout=UCI_TIMEOUT)
    config = entrypoint.render_config(template, env, options)
    with tempfile.TemporaryDirectory() as workdir:
        path = Path(workdir) / "config.yml"
        entrypoint.write_yaml(path, config)
        parsed = load_config(str(path)).engine
    if parsed.protocol != "uci" or parsed.interpreter or parsed.engine_options:
        raise ValueError("Offline smoke requires the packaged engine to use direct UCI")
    binary = Path(parsed.dir, parsed.name).resolve(strict=True)
    if binary.parent != entrypoint.ENGINE_DIR:
        raise ValueError("The configured engine is outside the image engine directory")
    return binary, parsed.working_dir, dict(parsed.uci_options.items())


def run_engine(binary, cwd, commands):
    result = subprocess.run([str(binary)], cwd=cwd, input=commands, capture_output=True,
                            text=True, timeout=UCI_TIMEOUT, check=True)
    return result.stdout.splitlines()


def handshake(binary, cwd):
    lines = run_engine(binary, cwd, "uci\nisready\nquit\n")
    if "uciok" not in lines or "readyok" not in lines:
        raise ValueError("The packaged engine did not acknowledge UCI readiness")


def engine_evidence(binary, cwd, options):
    lock = json.loads(WEIGHTS_LOCK.read_text())
    if os.environ["ENGINE_VERSION"] != lock["engine_version"]:
        raise ValueError("The weights lock must match the packaged engine release")
    blob = binary.read_bytes()
    if sha(blob) != lock["executable_sha256"]:
        raise ValueError("The packaged executable differs from the reviewed engine")
    offset = lock["offset"]
    embedded = blob[offset:offset + lock["length"]]
    if len(embedded) != lock["length"] or sha(embedded) != lock["weights_sha256"]:
        raise ValueError("The packaged weights differ from the reviewed engine")
    net = lock["net_id"]
    if options.get("EvalFile") not in (None, "", "<default>", "<empty>", net):
        raise ValueError("The bot configuration overrides the reviewed embedded weights")
    lines = run_engine(binary, cwd, f"uci\nsetoption name EvalFile value {net}\nisready\nquit\n")
    if f"info string EvalFile {net}: the embedded net" not in lines or "readyok" not in lines:
        raise ValueError("The engine did not confirm the reviewed embedded weights")
    return {
        "engine_version": lock["engine_version"],
        "executable_sha256": sha(blob),
        "effective_weights_sha256": sha(embedded),
        "net_id": net,
        "template_sha256": sha(entrypoint.TEMPLATE_PATH.read_bytes()),
        "uci_options": options,
    }


def self_game(binary, cwd, options):
    board = chess.Board(POSITION)
    game = chess.pgn.Game()
    game.setup(board)
    game.headers["Event"] = "Braveheart offline smoke"
    node = game
    with chess.engine.SimpleEngine.popen_uci(str(binary), cwd=cwd, timeout=UCI_TIMEOUT) as white:
        with chess.engine.SimpleEngine.popen_uci(str(binary), cwd=cwd, timeout=UCI_TIMEOUT) as black:
            for engine in (white, black):
                engine.configure(options)
                engine.ping()
            for _ in range(40):
                if board.is_game_over():
                    break
                engine = white if board.turn == chess.WHITE else black
                move = engine.play(board, chess.engine.Limit(depth=5), game=game).move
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
        "moves": len(board.move_stack), "result": outcome.result(),
        "termination": outcome.termination.name.lower(), "pgn_sha256": sha(pgn.encode()),
        "pgn": pgn,
    }


def main():
    mode = os.environ.get("LICHESS_ENABLED", "true")
    if mode == "true" and len(sys.argv) == 1:
        entrypoint.main()
        return
    if mode != "false" or sys.argv[1:] not in ([], ["smoke"]):
        raise ValueError("Offline smoke requires LICHESS_ENABLED=false")
    binary, cwd, options = offline_config()
    handshake(binary, cwd)
    if sys.argv[1:] == ["smoke"]:
        print(json.dumps({"uciok": True, "readyok": True, "config_valid": True,
                          "secret_resolved": True, **engine_evidence(binary, cwd, options),
                          "self_game": self_game(binary, cwd, options)}, sort_keys=True))
        return
    print(READY, flush=True)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    signal.pause()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, chess.engine.EngineError) as exc:
        sys.exit(f"Braveheart bot startup or verification failed ({type(exc).__name__}): {exc}")
