#pragma once

#include <array>
#include <cstdint>
#include <iosfwd>
#include <optional>
#include <string>
#include <string_view>
#include <vector>  // added

// Bitboard: 64-bit integer representing a set of squares
using Bitboard = std::uint64_t;

// One possible starting representation uses zero-based files and ranks, with a1 = 0 and h8 = 63.
constexpr int square(int file, int rank) { return rank * 8 + file; }
constexpr int file_of(int sq) { return sq % 8; }
constexpr int rank_of(int sq) { return sq / 8; }
constexpr bool on_board(int file, int rank) {
    return file >= 0 && file < 8 && rank >= 0 && rank < 8;
}

struct Position {
    std::array<char, 64> squares{};  // Uppercase is White, lowercase is Black, '\0' is empty.
    bool white_to_move = true;  // White moves first from startpos.
    // added: the rest of the game state that FEN and the rules need
    int castling = 0;       // 1 = K, 2 = Q, 4 = k, 8 = q
    int en_passant = -1;    // en passant target square, or -1
    int halfmove = 0;       // plies since the last capture or pawn move
    std::uint64_t key = 0;  // Zobrist hash of all of the above

    char piece_on(int square) const;
};

struct Move {
    int from, to;
    char promotion = '\0';  // Lowercase UCI piece letter for a promotion.
    bool operator==(const Move&) const = default;  // added
};
std::string to_uci(Move move);
Position start_position();
// Write the root split and return the total. nullopt means unfinished.
std::optional<std::uint64_t> perft(std::string_view position, int depth, std::ostream& out);
std::string search(std::string_view position, std::string_view limits);
void uci_loop(std::istream& in, std::ostream& out);
// added: the shared names for the rest of the project. Task 1 writes parse_fen; the others come later.
struct Game {  // the current position and the keys of the positions before it
    Position position;
    std::vector<std::uint64_t> history;
};
struct Limits {
    int depth = 64;
    std::int64_t millis = 10'000;  // time budget for this move
};
Position parse_fen(std::string_view fen);
Game setup(std::string_view text);  // "startpos [moves ...]" or "fen <FEN> [moves ...]"
std::vector<Move> legal_moves(const Position& pos);
Position play(const Position& pos, Move move);  // a new position; pos is unchanged
bool in_check(const Position& pos);
std::uint64_t perft(const Position& pos, int depth);
std::optional<Move> best_move(const Game& game, Limits limits);  // nullopt: no legal move
void use_evaluator(std::string_view name);                      // "Material" or "Pesto"
void clear_tables();                                             // ucinewgame
