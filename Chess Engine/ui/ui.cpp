#include <emscripten.h>
#include <raylib.h>
#include <algorithm> // added: std:: ranges::find_if, std::ranges::any_of
#include <string> // added
#include "chess.h" // added: the engine (setup, legal_moves, in_check, search, to_uci)

namespace {

constexpr int cell = 80;
constexpr int board = 8 * cell;
constexpr Color light{205, 210, 216, 255};
constexpr Color dark{120, 130, 142, 255};

// added: the game so far as UCI text, the side the engine plays, and the square the player picked (-1: none)
std::string game = "startpos moves";
bool engine_white = false;
int picked = -1;

// added: the square drawn in column `col` and row `row` (counted from the top).
// The board is turned around when the player has Black, so the player's pieces are always at the bottom.
int square_at(int col, int row) { return engine_white ? square(7 - col, row) : square(col, 7 - row); }

// added: the player clicked square `sq`: move the picked piece there if that is legal, else pick the piece on `sq`.
void click(const Position& pos, int sq) {
    const auto moves = legal_moves(pos);
    const auto move = std::ranges::find_if(moves, [&](Move m) { return m.from == picked && m.to == sq; });
    if (move != moves.end()) game += ' ' + to_uci(*move);  // a promotion becomes a queen, the first one listed
    picked = move == moves.end() && std::ranges::any_of(moves, [&](Move m) { return m.from == sq; }) ? sq : -1;
}


// added: why the game is a draw, or nullptr. Repetition: this position came up twice before (setup keeps the
// earlier positions in history). Fifty-move rule: 100 half-moves without a capture or a pawn move.
const char* draw_reason(const Game& g) {
    if (std::ranges::count(g.history, g.position.key) >= 2) return "Draw: repetition";
    return g.position.halfmove >= 100 ? "Draw: fifty-move rule" : nullptr;
}

void frame() {
    // added: W or B starts a new game, then the engine moves or the player clicks
    if (IsKeyPressed(KEY_W) || IsKeyPressed(KEY_B)) {  // W: play White, B: play Black
        game = "startpos moves";
        engine_white = IsKeyPressed(KEY_B);
        picked = -1;
    }
    if (const Position pos = setup(game).position; !legal_moves(pos).empty() && !draw_reason(setup(game))) {
        if (pos.white_to_move == engine_white) game += ' ' + search(game, "movetime 500");  // the engine's reply, as UCI text
        else if (IsMouseButtonPressed(MOUSE_BUTTON_LEFT) && GetMouseY() < board) click(pos, square_at(GetMouseX() / cell, GetMouseY() / cell));
    }
    BeginDrawing();
    ClearBackground(light);
    for (int row = 0; row < 8; ++row)
        for (int col = 0; col < 8; ++col)
            DrawRectangle(col * cell, row * cell, cell, cell, (row + col) % 2 ? dark : light);
    // added: the picked square, its legal targets, the pieces, and the game status
    const Position pos = setup(game).position;
    const auto moves = legal_moves(pos);
    for (int row = 0; row < 8; ++row)
        for (int col = 0; col < 8; ++col) {
            const int x = col * cell, y = row * cell, sq = square_at(col, row);
            if (sq == picked) DrawRectangle(x, y, cell, cell, Fade(YELLOW, 0.6f));
            if (std::ranges::any_of(moves, [&](Move m) { return m.from == picked && m.to == sq; }))
                DrawCircle(x + cell / 2, y + cell / 2, 10, Fade(DARKGREEN, 0.7f));  // a square the picked piece can go to
            if (const char piece = pos.squares[sq]) {
                const char letter[] = {char(piece & ~32), '\0'};  // K, Q, R, B, N or P
                DrawCircle(x + cell / 2, y + cell / 2, 30, piece < 'a' ? RAYWHITE : BLACK);
                DrawCircleLines(x + cell / 2, y + cell / 2, 30, DARKGRAY);
                DrawText(letter, x + cell / 2 - MeasureText(letter, 40) / 2, y + 20, 40, piece < 'a' ? BLACK : RAYWHITE);
            }
        }
        const char* status = moves.empty() ? (in_check(pos) ?
    "Checkmate: %s loses" : "Stalemate: a draw")
                                            : (in_check(pos) ? "%s to move: check!" : "%s to move");
    if(const char* reason = draw_reason(setup(game)); reason && !moves.empty()) status = reason;

        DrawText(TextFormat(status, pos.white_to_move ? "White" : "Black"), 10, board + 10, 20, BLACK);
        const char* hint = "W / B: new game as White / Black";
        DrawText(hint, board - 10 - MeasureText(hint, 20), board + 10, 20, DARKGRAY);
        EndDrawing();
}

}  // namespace

// Add piece drawing, clicks and game status here. Use UCI text for the engine's reply.
void run_ui() {
    InitWindow(board, board + 40, "CS321 Chess");  // added 40 pixels below the board for the status line
    emscripten_set_main_loop(frame, 0, true);
}
