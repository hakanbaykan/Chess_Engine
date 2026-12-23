# CS321 Chess Engine

A chess engine written in C++20, with a board in the browser to play against it.
It is a group project for the CS321 course.

- **Full chess rules:** castling, en passant, promotion, check, checkmate, stalemate and FEN positions.
- **UCI:** the engine speaks the standard text protocol for chess engines.
- **Browser board:** click to move, play either side, and see check, checkmate, stalemate and draws.
- **No libraries in the engine:** only the C++ standard library. The board uses [raylib](https://www.raylib.com).

## Build and test

You need CMake 3.25+, Ninja, Python 3, Catch2 3 and a C++23 compiler.
For C++20, add `-DCS321_CXX_STANDARD=20` to the first command.

```bash
cmake --preset native
cmake --build --preset native
ctest --preset native
```

This runs 23 tests: 21 course checks and 2 unit tests.

## Use the engine

Start it with `./build/native/engine`, then type UCI commands:

```text
position startpos moves e2e4
go depth 4
bestmove d7d5
```

| Command | What it does |
| --- | --- |
| `position startpos moves e2e4 …` | Set the position from the start of the game |
| `position fen <FEN> moves …` | Set the position from a FEN |
| `go depth N` | Search N half-moves deep (one half-move = one player's turn) |
| `go movetime T` | Think for T milliseconds |
| `go wtime W btime B winc X binc Y` | Play with a game clock |
| `go perft N` | Count all positions N half-moves deep (tests the rules) |
| `quit` | Close the engine |

## Play on the board

On the course platform, press **Run (Web)** and open the **Preview** tab.

To build it yourself, you need [Emscripten](https://emscripten.org) and raylib built for the web:

```bash
cmake --preset web
cmake --build --preset web
python3 -m http.server --directory build/web
```

Then open <http://localhost:8000>.

- **Move:** click a piece, then click one of the green dots.
- **New game:** press **W** to play White or **B** to play Black.
- A pawn that reaches the last rank always becomes a queen.

## How it works

The engine looks one move ahead, then two, then three, until its time is up, and plays the best move it found.
It uses alpha-beta search and scores a position by its pieces and where they stand.
[DESIGN.md](DESIGN.md) explains the choices we made and what we left out.

| Path | What is inside |
| --- | --- |
| `engine/chess.cpp` | Rules, search and evaluation |
| `engine/uci.cpp` | UCI commands |
| `ui/ui.cpp` | The browser board |
| `tests/` | Course checks, unit tests and the token counter |
| `docs/ASSIGNMENT.md` | The original course assignment |

## Authors

Hakan Baykan, Ata Toygar Arı and Arda Sadıkoğlu.
Code was written with help from the course AI (Qwen3.5 9B).
