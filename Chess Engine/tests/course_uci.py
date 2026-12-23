#!/usr/bin/env python3
"""Public CTest checks for the engine's stdin/stdout protocol."""

import argparse
from collections import Counter
import json
import os
import re
import selectors
import subprocess
import sys
from time import monotonic
from typing import NamedTuple


STARTPOS_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
ENDGAME = "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"
PROMOTIONS = "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1"
PROMOTION_CAPTURE = "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8"
TIMEOUT = 5
SMOKE_COMMANDS = ("unknown-cs321-command 1 2", "setoption name UCI_Elo value 1500")


class Trial(NamedTuple):
    position: str
    command: str
    expected: int | str | None
    description: str
    hint: str
    timeout: float = TIMEOUT


def perft(position, depth, nodes, description, hint):
    return Trial(position, f"go perft {depth}", nodes, description, hint)


CHECKS = {
    "smoke": ("UCI handshake", Trial("", "", None, "A fresh engine starts in the initial position",
              "UCI identification, readiness, new game, or clean exit")),
    # Stockfish 19: position startpos / go perft 1 and 2.
    "perft.startpos_depth_1": ("Starting position at depth 1",
        perft("startpos", 1, 20, "White to move from the initial board", "pawn pushes or knight moves")),
    "perft.startpos_depth_2": ("Starting position at depth 2",
        perft("startpos", 2, 400, "White moves and Black replies from the initial board",
              "Black's pawn or knight replies, or alternating sides")),
    # Stockfish 19: position fen <position below> / go perft 2.
    "perft.kiwipete": ("Kiwipete castling and king safety",
        perft(f"fen {KIWIPETE}", 2, 2039, "Both armies have castling rights in a crowded middlegame",
              "castling, pinned pieces, or king safety after a reply")),
    "perft.endgame": ("Endgame rook and pawn legality",
        perft(f"fen {ENDGAME}", 2, 191, "Each side has a rook and pawns near the kings",
              "rook checks, pawn captures, or en passant after a double push")),
    "perft.promotions": ("Promotion and check in a crowded position",
        perft(f"fen {PROMOTIONS}", 2, 264, "White is in check and pawns are close to promotion",
              "check evasions or promotion in the replies")),
    "perft.promotion_capture": ("Promotion by capture in a crowded position",
        perft(f"fen {PROMOTION_CAPTURE}", 2, 1486, "White's d7 pawn can capture on c8 and promote",
              "all four capture promotions or the legality of the replies")),
    # Stockfish 19: position <position and moves below> / go perft 2.
    "perft.startpos_moves": ("Opening moves and en passant",
        perft("startpos moves e2e4 a7a6 e4e5 d7d5", 2, 781, "Black just played d7d5 beside White's e5 pawn",
              "playing the moves in order or allowing the immediate en passant capture")),
    "perft.fen_moves_castling": ("Board after a castling move",
        perft(f"fen {KIWIPETE} moves e1g1", 2, 2059, "White has just castled kingside from Kiwipete",
              "moving the rook as well as the king, clearing rights, or switching sides")),
    "perft.fen_moves_promotion": ("Board after a promotion move",
        perft(f"fen {PROMOTION_CAPTURE} moves d7c8n", 2, 1607, "White has just captured on c8 and promoted to a knight",
              "removing the captured piece or placing the chosen promotion piece")),
    # Stockfish 19: position startpos / go perft 3.
    "perft.startpos_depth_3": ("Starting position at depth 3",
        perft("startpos", 3, 8902, "White moves again after Black's first reply",
              "pawn captures, newly opened lines, or carrying the position across turns")),
    # Stockfish 19: position fen <each position below> / go perft 1.
    "perft.castling": ("Castling rights and safe paths",
        perft("fen 4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1, 26, "White can castle on either side",
              "kingside or queenside castling"),
        perft("fen r3k2r/8/8/8/8/8/8/4K3 b kq - 0 1", 1, 26, "Black can castle on either side",
              "Black's kingside or queenside castling"),
        perft("fen 4k3/8/8/8/8/8/8/R3K2R w - - 0 1", 1, 24, "White's king and rooks are home without castling rights",
              "requiring castling rights even when the squares are clear"),
        perft("fen 4k3/8/8/8/8/8/8/RN2K2R w KQ - 0 1", 1, 25, "White's b1 knight blocks queenside castling",
              "requiring every square between rook and king to be empty"),
        perft("fen 1k2r3/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1, 4, "Black's e8 rook checks White's king before it can castle",
              "forbidding castling out of check"),
        perft("fen 4kr2/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1, 23, "Black's f8 rook attacks White's kingside crossing square",
              "forbidding castling through attack"),
        perft("fen 4k1r1/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1, 25, "Black's g8 rook attacks White's kingside landing square",
              "forbidding castling into check")),
    "perft.en_passant": ("En passant and king safety",
        perft("fen 4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", 1, 7, "White's e5 pawn can capture en passant on d6",
              "accepting the en passant target square from FEN"),
        perft("fen 4k3/8/8/r4pPK/8/8/8/8 w - f6 0 1", 1, 4, "An en passant capture on f6 would open the a5 rook's line to White's king",
              "checking king safety after removing both pawns from the fifth rank")),
    "perft.promotion": ("All four promotions, with and without capture",
        perft("fen 1r2k3/P7/8/8/8/8/8/4K3 w - - 0 1", 1, 13, "White's a7 pawn can advance to a8 or capture the rook on b8",
              "queen, rook, bishop, or knight promotion on either destination")),
    "perft.check_evasion": ("Legal moves in check",
        perft("fen k3r3/8/8/8/8/8/3B4/4K3 w - - 0 1", 1, 4, "White can block the e8 rook with the bishop or move the king to safety",
              "allowing blocks and excluding moves that leave the king in check")),
    # Stockfish 19: position <position below> / go perft 1, to list legal replies.
    "search.depth": ("Legal reply to check at fixed depth",
        Trial("fen 7k/8/6K1/8/8/8/8/7R b - - 0 1", "go depth 2", "h8g8",
              "Black's king has one escape from the h-file rook", "searching only legal check evasions")),
    "search.movetime": ("Legal reply within a fixed move time",
        Trial("startpos moves d2d4 d7d5", "go movetime 100",
              "a2a3 a2a4 b1a3 b1c3 b1d2 b2b3 b2b4 c1d2 c1e3 c1f4 c1g5 c1h6 c2c3 c2c4 "
              "d1d2 d1d3 e1d2 e2e3 e2e4 f2f3 f2f4 g1f3 g1h3 g2g3 g2g4 h2h3 h2h4",
              "White to move after both d-pawns advance", "honoring move time and returning a legal move", 1.5)),
    "search.clock": ("Legal reply with a game clock",
        Trial("startpos moves e2e4", "go wtime 60000 btime 1000 winc 5000 binc 100",
              "a7a5 a7a6 b7b5 b7b6 b8a6 b8c6 c7c5 c7c6 d7d5 d7d6 e7e5 e7e6 "
              "f7f5 f7f6 g7g5 g7g6 g8f6 g8h6 h7h5 h7h6",
              "Black has one second left after White plays e2e4",
              "using Black's time and increment and returning a legal move", 2)),
    "search.terminal": ("No move in checkmate",
        Trial("fen 7k/6Q1/6K1/8/8/8/8/8 b - - 0 1", "go depth 2", "0000",
              "Black is in check and has no legal move", "recognizing checkmate and replying bestmove 0000")),
    # Stockfish 19: setoption name MultiPV value 40 / position fen <position below> / go depth 2.
    "search.mate_in_1": ("Find the only mate in one",
        Trial("fen 7k/8/5KQ1/8/8/8/8/8 w - - 0 1", "go depth 2", "g6g7",
              "White's queen can mate Black on g7", "preferring immediate checkmate over other legal moves")),
    # Stockfish 19: position fen <position below> / go depth 2 gives (none); go perft 1 gives 0.
    "search.stalemate": ("No move in stalemate",
        Trial("fen 7k/5K2/6Q1/8/8/8/8/8 b - - 0 1", "go depth 2", "0000",
              "Black has no legal move and is out of check", "recognizing stalemate and replying bestmove 0000")),
}

# Generated from the public trials by tests/chess-grader/gen_roots.py.
ROOTS = {
    ("startpos", 1):
        "a2a3 a2a4 b1a3 b1c3 b2b3 b2b4 c2c3 c2c4 d2d3 d2d4 e2e3 e2e4 f2f3 f2f4 g1f3 g1h3 g2g3 g2g4 h2h3 h2h4",
    ("fen 4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1):
        "a1a2 a1a3 a1a4 a1a5 a1a6 a1a7 a1a8 a1b1 a1c1 a1d1 e1c1 e1d1 e1d2 e1e2 e1f1 e1f2 e1g1 h1f1 h1g1 h1h2 h1h3 h1h4 h1h5 h1h6 h1h7 h1h8",
    ("fen r3k2r/8/8/8/8/8/8/4K3 b kq - 0 1", 1):
        "a8a1 a8a2 a8a3 a8a4 a8a5 a8a6 a8a7 a8b8 a8c8 a8d8 e8c8 e8d7 e8d8 e8e7 e8f7 e8f8 e8g8 h8f8 h8g8 h8h1 h8h2 h8h3 h8h4 h8h5 h8h6 h8h7",
    ("fen 4k3/8/8/8/8/8/8/R3K2R w - - 0 1", 1):
        "a1a2 a1a3 a1a4 a1a5 a1a6 a1a7 a1a8 a1b1 a1c1 a1d1 e1d1 e1d2 e1e2 e1f1 e1f2 h1f1 h1g1 h1h2 h1h3 h1h4 h1h5 h1h6 h1h7 h1h8",
    ("fen 4k3/8/8/8/8/8/8/RN2K2R w KQ - 0 1", 1):
        "a1a2 a1a3 a1a4 a1a5 a1a6 a1a7 a1a8 b1a3 b1c3 b1d2 e1d1 e1d2 e1e2 e1f1 e1f2 e1g1 h1f1 h1g1 h1h2 h1h3 h1h4 h1h5 h1h6 h1h7 h1h8",
    ("fen 1k2r3/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1):
        "e1d1 e1d2 e1f1 e1f2",
    ("fen 4kr2/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1):
        "a1a2 a1a3 a1a4 a1a5 a1a6 a1a7 a1a8 a1b1 a1c1 a1d1 e1c1 e1d1 e1d2 e1e2 h1f1 h1g1 h1h2 h1h3 h1h4 h1h5 h1h6 h1h7 h1h8",
    ("fen 4k1r1/8/8/8/8/8/8/R3K2R w KQ - 0 1", 1):
        "a1a2 a1a3 a1a4 a1a5 a1a6 a1a7 a1a8 a1b1 a1c1 a1d1 e1c1 e1d1 e1d2 e1e2 e1f1 e1f2 h1f1 h1g1 h1h2 h1h3 h1h4 h1h5 h1h6 h1h7 h1h8",
    ("fen 4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", 1):
        "e1d1 e1d2 e1e2 e1f1 e1f2 e5d6 e5e6",
    ("fen 4k3/8/8/r4pPK/8/8/8/8 w - f6 0 1", 1):
        "g5g6 h5g6 h5h4 h5h6",
    ("fen 1r2k3/P7/8/8/8/8/8/4K3 w - - 0 1", 1):
        "a7a8b a7a8n a7a8q a7a8r a7b8b a7b8n a7b8q a7b8r e1d1 e1d2 e1e2 e1f1 e1f2",
    ("fen k3r3/8/8/8/8/8/3B4/4K3 w - - 0 1", 1):
        "d2e3 e1d1 e1f1 e1f2",
}

SKIP = 77
STARTER = "info string cs321-starter"
MAX_REPLY_BYTES = 64 * 1024
MOVE = r"[a-h][1-8][a-h][1-8][qrbn]?"
DIVIDE = re.compile(rf"{MOVE}:\s*[0-9]+")
NODES = re.compile(r"Nodes searched:\s*([0-9]+)")
BESTMOVE = re.compile(rf"bestmove\s+({MOVE}|0000)(?:\s+ponder\s+{MOVE})?")


def perft_stdout_line(line):
    return not line or line.startswith("info ") or DIVIDE.fullmatch(line) or NODES.fullmatch(line)


def perft_stdout_error(line):
    sample = repr(line[:80])[1:-1][:80]
    return (f"go perft printed an extra line: '{sample}'. Remove that print or write it to std::cerr; "
            "go perft may print only <move>: <count> lines, info ... lines and Nodes searched: N.")


class CheckFailed(Exception):
    def __init__(self, message, observed, diff=None):
        super().__init__(message)
        self.observed = observed
        self.diff = diff


class ProtocolError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise ProtocolError(message)


class Engine:
    """Read stdout a line at a time with a deadline, while stdin stays open."""

    def __init__(self, process, selector):
        self.process = process
        self.selector = selector
        self.buffer = bytearray()
        self.commands = []
        self.reported = None
        selector.register(process.stdout, selectors.EVENT_READ)

    def send(self, command):
        self.commands.append(command)
        if command.startswith("go "):
            self.reported = None
        print(f"> {command}", flush=True)
        try:
            self.process.stdin.write((command + "\n").encode())
            self.process.stdin.flush()
        except BrokenPipeError:
            self.check_exit(self.exit_after_eof(), before_reply=True)
            raise ProtocolError(f"Your engine closed stdin before accepting {command!r}") from None

    def exit_after_eof(self):
        # Pipe EOF can become visible just before the child can be reaped.
        try:
            return self.process.wait(timeout=0.1)
        except subprocess.TimeoutExpired:
            return None

    def check_exit(self, code, *, before_reply=False):
        after_reply = f" after printing {self.reported}" if self.reported else ""
        if code is not None and code < 0:
            raise ProtocolError(f"Your engine crashed (signal {-code}){after_reply}")
        if code:
            raise ProtocolError(f"Your engine exited with code {code}{after_reply}")
        if code == 0 and before_reply:
            raise ProtocolError(f"Your engine exited with code 0 before replying to {self.commands[-1]!r}")

    def receive(self, until, timeout=TIMEOUT, accepts=None, malformed=None):
        deadline = monotonic() + timeout
        lines = []
        bytes_read = len(self.buffer)
        while monotonic() < deadline:
            end = self.buffer.find(b"\n")
            if end >= 0:
                line = self.buffer[:end].decode("utf-8", errors="replace").removesuffix("\r")
                del self.buffer[:end + 1]
                lines.append(line)
                if until is not None and until(line.strip()):
                    return lines
                if accepts is not None and not accepts(line.strip()):
                    if malformed is not None:
                        raise ProtocolError(malformed(line))
                    raise ProtocolError(f"Malformed reply to {self.commands[-1]!r}: {line[:200]!r}")
                continue
            if not self.selector.select(max(0, deadline - monotonic())):
                break
            chunk = os.read(self.process.stdout.fileno(), 4096)
            if not chunk:
                if until is not None:
                    self.check_exit(self.exit_after_eof(), before_reply=True)
                    if self.buffer:
                        raise ProtocolError(f"Unfinished stdout line after {self.commands[-1]!r}: {bytes(self.buffer[:200])!r}")
                    raise ProtocolError(f"Your engine closed stdout before replying to {self.commands[-1]!r}")
                return lines
            bytes_read += len(chunk)
            require(bytes_read <= MAX_REPLY_BYTES, "engine output exceeded the reply limit")
            self.buffer.extend(chunk)
        self.check_exit(self.process.poll(), before_reply=until is not None)
        if until is None:
            raise ProtocolError(f"Your engine did not close stdout within {timeout:g} s of quit")
        raise ProtocolError(f"No reply within {timeout:g} s to {self.commands[-1]!r}. Received {lines[:12]!r}")

    def ready(self):
        after_perft = self.commands and self.commands[-1].startswith("go perft ")
        self.send("isready")
        lines = self.receive(lambda line: line == "readyok", accepts=perft_stdout_line if after_perft else None,
                             malformed=perft_stdout_error if after_perft else None)
        reply = [line.strip() for line in lines if line.strip()]
        require(reply == ["readyok"], f"expected readyok, received {reply[:12]!r}")

    def handshake(self):
        self.send("uci")
        reply = [line.strip() for line in self.receive(lambda line: line == "uciok") if line.strip()]
        for field in ("id name", "id author"):
            require(any(line.startswith(field + " ") for line in reply), f"missing {field}")
        require(all(line.startswith(("id name ", "id author ", "option ", "info ")) or line == "uciok"
                    for line in reply), f"unexpected UCI handshake: {reply[:12]!r}")
        require(not any(line.startswith(STARTER) for line in reply), "starter marker during UCI handshake")
        self.ready()

    def quit(self):
        self.send("quit")
        reply = self.receive(None)
        try:
            self.check_exit(self.process.wait(timeout=TIMEOUT))
        except subprocess.TimeoutExpired:
            raise ProtocolError(f"Your engine did not exit within {TIMEOUT:g} s of quit") from None
        require(not self.buffer.strip(), "unfinished stdout line after quit")
        require(not any(line.strip() for line in reply), f"unexpected stdout after quit: {reply[:12]!r}")


def unfinished(reply, feature, placeholder):
    if not any(line.strip().startswith(STARTER) for line in reply):
        return False
    require(reply == [f"{STARTER} {feature}", placeholder],
            f"expected the exact unstarted {feature} reply, received {reply[:12]!r}")
    return True


def root_pattern(position, missing, extra):
    if position == "startpos":
        fen = STARTPOS_FEN
    elif position.startswith("fen ") and " moves " not in position:
        fen = position[4:]
    else:
        return ""
    placement, turn, *_ = fen.split()
    board = {}
    for rank, row in zip("87654321", placement.split("/")):
        squares = "".join(" " * int(piece) if piece.isdigit() else piece for piece in row)
        board.update({file + rank: piece for file, piece in zip("abcdefgh", squares) if piece != " "})

    white = turn == "w"
    side, opponent = ("White", "Black") if white else ("Black", "White")
    wrong_side = empty = own_piece = 0
    for move in extra:
        source = board.get(move[:2])
        target = board.get(move[2:4])
        if source is None:
            empty += 1
        elif source.isupper() != white:
            wrong_side += 1
        elif target is not None and target.isupper() == white:
            own_piece += 1

    pawn, home, landing = ("P", "2", "4") if white else ("p", "7", "5")
    pushes = sum(board.get(move[:2]) == pawn and move[0] == move[2] and move[1] == home and move[3] == landing
                 for move in missing)
    knights = sum(board.get(move[:2]) in ("N", "n") for move in missing)
    facts = [
        (wrong_side, f"{wrong_side} extra {'move starts' if wrong_side == 1 else 'moves start'} "
                     f"from {opponent} pieces, with only {side} to move"),
        (empty, f"{empty} extra {'move starts' if empty == 1 else 'moves start'} on empty squares"),
        (own_piece, f"{own_piece} extra {'move lands' if own_piece == 1 else 'moves land'} on {side}'s own pieces"),
        (pushes, f"missing: {pushes} two-square pawn {'push' if pushes == 1 else 'pushes'} from rank {home}"),
        (knights, f"missing: {knights} knight {'move' if knights == 1 else 'moves'}"),
    ]
    facts.sort(key=lambda fact: fact[0], reverse=True)
    return ". ".join(text for count, text in facts[:2] if count)[:160]


def root_diff(trial, reply, observed):
    depth = int(trial.command.split()[-1])
    expected = ROOTS.get((trial.position, depth))
    if expected is None:
        return None
    diff = {"unit": "moves", "expected": trial.expected, "input": f"position {trial.position} / {trial.command}"}
    if observed <= (1 << 53) - 1:
        diff["observed"] = observed
    listed = Counter(line.partition(":")[0] for raw in reply if DIVIDE.fullmatch(line := raw.strip()))
    if not listed:
        diff["probe"] = ("Print one line per root move as <move>: <count>, for example e2e4: 1, before the total. "
                         "This check then names missing, extra and duplicate moves.")
        return diff
    expected = set(expected.split())
    lists = {"missing": expected - listed.keys(), "extra": listed.keys() - expected,
             "duplicate": {move for move, count in listed.items() if count > 1}}
    diff.update({key: sorted(moves)[:8] for key, moves in lists.items()})
    diff["more"] = {key: len(moves) - 8 for key, moves in lists.items() if len(moves) > 8}
    if depth == 1 and (pattern := root_pattern(trial.position, lists["missing"], lists["extra"])):
        diff["note"] = pattern
    return diff


def check_perft(engine, trial):
    reply = engine.receive(lambda line: line.startswith("Nodes searched"), accepts=perft_stdout_line,
                           malformed=perft_stdout_error)
    match = NODES.fullmatch(reply[-1].strip())
    if not match:
        raise ProtocolError(perft_stdout_error(reply[-1]))
    engine.reported = "the count"
    if unfinished(reply, "perft", "Nodes searched: 0"):
        return SKIP
    observed = int(match[1])
    if observed != trial.expected:
        raise CheckFailed(f"expected Nodes searched: {trial.expected}, received {reply[-1]!r}", match[1],
                          root_diff(trial, reply, observed))
    return 0


def check_search(engine, trial):
    reply = engine.receive(lambda line: line.startswith("bestmove"), trial.timeout,
                           accepts=lambda line: not line or line.startswith("info "))
    match = BESTMOVE.fullmatch(reply[-1].strip())
    require(match and not (match[1] == "0000" and "ponder" in match[0]),
            f"Malformed bestmove reply: {reply[-1][:200]!r}")
    engine.reported = "bestmove"
    if unfinished(reply, "search", "bestmove 0000"):
        return SKIP
    if match[1] not in trial.expected.split():
        raise CheckFailed(f"expected bestmove in [{trial.expected}], received {reply[-1]!r}", match[1])
    return 0


def explain_failure(title, trial, error, commands):
    if not isinstance(error, CheckFailed):
        verdict = str(error) if isinstance(error, ProtocolError) else f"Could not run your engine: {error}"
        return f"FAIL: {title}. {verdict.removesuffix('.')}. Console: {' / '.join(commands)}"

    observed = error.observed
    if isinstance(trial.expected, int):
        unit = "moves" if trial.command == "go perft 1" else "move sequences"
        verdict = f"Your engine found {observed} {unit}, the correct number is {trial.expected}"
    else:
        want = "a legal move" if " " in trial.expected else f"bestmove {trial.expected}"
        verdict = f"Your engine replied bestmove {observed}, expected {want}"
    commands = (f"position {trial.position}", trial.command, "quit")
    pattern = error.diff and error.diff.get("note")
    note = f"Pattern: {pattern}. " if pattern else ""
    return (f"FAIL: {title}. {verdict}. {trial.description}. "
            f"{note}Probably missing/wrong: {trial.hint}. Console: {' / '.join(commands)}")


def run(binary, case):
    title, *trials = CHECKS[case]
    trial = trials[0]
    engine = None
    try:
        with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    engine = Engine(process, selector)
                    engine.handshake()
                    result = 0
                    if case == "smoke":
                        for command in SMOKE_COMMANDS:
                            engine.send(command)
                        engine.ready()
                        engine.send("ucinewgame")
                        engine.ready()
                    else:
                        check = check_perft if case.startswith("perft.") else check_search
                        for trial in trials:
                            engine.send(f"position {trial.position}")
                            engine.send(trial.command)
                            try:
                                result = max(result, check(engine, trial))
                            except CheckFailed:
                                # Only give a chess hint if the engine still responds and shuts down cleanly.
                                engine.ready()
                                engine.quit()
                                raise
                            engine.ready()  # Catch duplicate replies before the next position.
                    engine.quit()
            finally:
                if process.poll() is None:
                    process.kill()
    except (CheckFailed, ProtocolError, OSError, ValueError) as error:
        commands = engine.commands if engine and engine.commands else ["uci", "isready"]
        if commands[-1] != "quit":
            commands = [*commands, "quit"]
        print(f"{case}: {error}", file=sys.stderr)
        print(explain_failure(title, trial, error, commands), file=sys.stderr)
        if isinstance(error, CheckFailed) and error.diff is not None:
            print("CS321-DIFF " + json.dumps(error.diff, separators=(",", ":")), file=sys.stderr)
        return 1
    if result == SKIP:
        print(f"{case}: starter feature is unfinished")
    else:
        print(f"PASS: {title}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="list the course case names")
    parser.add_argument("engine", nargs="?")
    parser.add_argument("case", nargs="?")
    args = parser.parse_args()
    if args.list:
        print(*CHECKS, sep="\n")
        return 0
    if not args.engine or args.case not in CHECKS:
        parser.error("supply an engine executable and a case listed by --list")
    return run(args.engine, args.case)


if __name__ == "__main__":
    sys.exit(main())
