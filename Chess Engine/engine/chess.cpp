#include "chess.h"

#include <algorithm>
#include <bit>               // added
#include <initializer_list>  // added
#include <ostream>
#include <sstream>           // added
#include <cstdlib>           // added (Task 2): std::abs
#include <utility>           // added (Task 2): std::swap
#include <chrono>            // added (Task 3): the search clock
#include <functional>        // added (Task 3): std::greater
#include <vector>


char Position::piece_on(int square) const {
    return squares.at(square);
}

// added: tables and hashing, hidden inside this file
namespace {

// For every square, the squares one fixed step away (knight jumps, king steps, pawn captures).
// Built by the compiler, so wrap-around (h1 + 1 = a2) is ruled out once, by on_board.
constexpr auto step_table(std::initializer_list<std::array<int, 2>> steps) {
    std::array<Bitboard, 64> table{};
    for (int sq = 0; sq < 64; ++sq)
        for (auto [df, dr] : steps)
            if (on_board(file_of(sq) + df, rank_of(sq) + dr))
                table[sq] |= Bitboard{1} << square(file_of(sq) + df, rank_of(sq) + dr);
    return table;
}
constexpr auto knight_attacks = step_table({{1, 2}, {2, 1}, {2, -1}, {1, -2}, {-1, -2}, {-2, -1}, {-2, 1}, {-1, 2}});
constexpr auto king_attacks = step_table({{1, 0}, {1, 1}, {0, 1}, {-1, 1}, {-1, 0}, {-1, -1}, {0, -1}, {1, -1}});
constexpr std::array pawn_attacks{step_table({{-1, 1}, {1, 1}}), step_table({{-1, -1}, {1, -1}})};
static_assert(std::popcount(knight_attacks[0]) == 2);       // a1: b3, c2
static_assert(king_attacks[63] == 0x40C0000000000000);      // h8: g8, g7, h7
static_assert(pawn_attacks[0][square(0, 1)] == Bitboard{1} << square(1, 2));  // a2 pawn hits b3

// Zobrist keys: 12 x 64 pieces, 16 castling states, 8 en passant files, 1 side to move (splitmix64).
constexpr auto zobrist = [] {
    std::array<std::uint64_t, 12 * 64 + 16 + 8 + 1> keys{};
    std::uint64_t state = 0;
    for (auto& key : keys) {
        auto z = state += 0x9E3779B97F4A7C15;
        z = (z ^ z >> 30) * 0xBF58476D1CE4E5B9;
        z = (z ^ z >> 27) * 0x94D049BB133111EB;
        key = z ^ z >> 31;
    }
    return keys;
}();
static_assert(zobrist[0] != zobrist[1]);

// One 64-bit fingerprint of the position, for repetition checks and the transposition table.
std::uint64_t hash(const Position& pos) {
    auto key = zobrist[768 + pos.castling] ^ (pos.white_to_move ? 0 : zobrist[792]);
    if (pos.en_passant >= 0) key ^= zobrist[784 + file_of(pos.en_passant)];
    for (int sq = 0; sq < 64; ++sq)
        if (pos.squares[sq]) key ^= zobrist[std::string_view("PNBRQKpnbrqk").find(pos.squares[sq]) * 64 + sq];
    return key;
}

// added (Task 2): attack detection
// Is this piece one of the given side's? Uppercase letters come before lowercase ones; '\0' is nobody's.
bool own(char piece, bool white) { return piece && (piece < 'a') == white; }

// The 8 sliding directions as (file, rank) steps: 4 for the rook, then 4 for the bishop. The queen uses all 8.
constexpr std::array<std::array<int, 2>, 8> directions{{{0, 1}, {1, 0}, {0, -1}, {-1, 0}, {1, 1}, {1, -1}, {-1, -1}, {-1, 1}}};

// Can the given side capture on this square? Look outward from the square for each kind of attacker.
bool attacked(const Position& pos, int sq, bool by_white) {
    const auto any = [&](Bitboard from, char piece) {  // does an attacking `piece` stand on one of these squares?
        for (; from; from &= from - 1)
            if (pos.squares[std::countr_zero(from)] == (by_white ? piece : piece + 32)) return true;
        return false;
    };
    if (any(knight_attacks[sq], 'N') || any(king_attacks[sq], 'K') || any(pawn_attacks[by_white][sq], 'P')) return true;
    for (int d = 0; d < 8; ++d) {
        const auto [df, dr] = directions[d];
        for (int f = file_of(sq) + df, r = rank_of(sq) + dr; on_board(f, r); f += df, r += dr)
            if (const char p = pos.squares[square(f, r)]) {  // the first piece on this line
                if (own(p, by_white) && ((p | 32) == 'q' || (p | 32) == "rb"[d / 4])) return true;
                break;
            }
    }
    return false;
}

// Is this side's king attacked?
bool king_attacked(const Position& pos, bool white) {
    const auto king = std::ranges::find(pos.squares, white ? 'K' : 'k') - pos.squares.begin();
    return attacked(pos, int(king), !white);
}

// added (Task 2): every move the side to move could make if checks did not matter.
// Castling already refuses to start in check or to cross an attacked square; legal_moves() removes the rest.
std::vector<Move> pseudo_moves(const Position& pos) {
    std::vector<Move> moves;
    const bool white = pos.white_to_move;
    const int up = white ? 1 : -1;
    const auto add = [&](int from, int to) {  // a pawn reaching the last rank becomes a queen, rook, bishop or knight
        if ((pos.squares[from] | 32) == 'p' && (rank_of(to) == 0 || rank_of(to) == 7))
            for (const char promotion : std::string_view("qrbn")) moves.push_back({from, to, promotion});
        else
            moves.push_back({from, to});
    };
    for (int sq = 0; sq < 64; ++sq) {
        const char piece = pos.squares[sq];
        if (!own(piece, white)) continue;
        const int file = file_of(sq), rank = rank_of(sq);
        const auto jump = [&](Bitboard targets) {  // knight and king: each target that is empty or an enemy
            for (; targets; targets &= targets - 1)
                if (const int to = std::countr_zero(targets); !own(pos.squares[to], white)) add(sq, to);
        };
        switch (piece | 32) {
        case 'p':
            if (!pos.squares[square(file, rank + up)]) {
                add(sq, square(file, rank + up));
                if (rank == (white ? 1 : 6) && !pos.squares[square(file, rank + 2 * up)]) add(sq, square(file, rank + 2 * up));
            }
            for (Bitboard targets = pawn_attacks[!white][sq]; targets; targets &= targets - 1)
                if (const int to = std::countr_zero(targets); own(pos.squares[to], !white) || to == pos.en_passant) add(sq, to);
            break;
        case 'n': jump(knight_attacks[sq]); break;
        case 'k': jump(king_attacks[sq]); break;
        default:  // bishop, rook, queen: slide each way until the edge or a piece
            for (int d = (piece | 32) == 'b' ? 4 : 0; d < ((piece | 32) == 'r' ? 4 : 8); ++d) {
                const auto [df, dr] = directions[d];
                for (int f = file + df, r = rank + dr; on_board(f, r); f += df, r += dr) {
                    const int to = square(f, r);
                    if (own(pos.squares[to], white)) break;
                    add(sq, to);
                    if (pos.squares[to]) break;  // captured an enemy piece: stop here
                }
            }
        }
    }
    for (const int side : {0, 1}) {  // castling: 0 = king side, 1 = queen side (the king is on the e-file, so +-1 stays on its rank)
        const int king = white ? 4 : 60, step = side ? -1 : 1;
        if ((pos.castling & ((white ? 1 : 4) << side)) && !pos.squares[king + step] && !pos.squares[king + 2 * step] &&
            (!side || !pos.squares[king - 3]) && !attacked(pos, king, !white) && !attacked(pos, king + step, !white))
            moves.push_back({king, king + 2 * step});
    }
    return moves;
}

// added (Task 3): evaluation and search
// Material in centipawns, in the order "pnbrqk". An empty square ('\0') is worth 0.
int value(char piece) {
    const auto i = std::string_view("pnbrqk").find(char(piece | 32));
    return i < 6 ? std::array{100, 320, 330, 500, 900, 0}[i] : 0;
}

// The score for the side to move: material, plus a bonus for central pieces and for pawns that advance
// (more for the centre pawns).
int evaluate(const Position& pos) {
    int score = 0;
    for (int sq = 0; sq < 64; ++sq)
        if (const char piece = pos.squares[sq]) {
            const char type = piece | 32;
            const int file = 7 - std::abs(2 * file_of(sq) - 7), rank = 7 - std::abs(2 * rank_of(sq) - 7);  // 0 at the edge, 6 in the middle
            const int advance = piece < 'a' ? rank_of(sq) : 7 - rank_of(sq);  // ranks walked from its own side
            const int points = value(piece) + (type == 'p' ? advance * (4 + file) : type == 'k' ? 0 : 2 * (file + rank));
            score += own(piece, pos.white_to_move) ? points : -points;
        }
    return score;
}

// The search stops when the clock passes this time; best_move() then throws the unfinished result away.
std::chrono::steady_clock::time_point deadline;

// Negamax with alpha-beta: the best score the side to move can reach within `depth` moves.
// At depth 0 and below it keeps trying captures only (quiescence), so it never stops in the middle of an exchange.
int negamax(const Position& pos, int depth, int alpha, int beta, int ply) {
    if (std::chrono::steady_clock::now() > deadline) return 0;
    auto moves = legal_moves(pos);
    if (moves.empty()) return in_check(pos) ? ply - 30000 : 0;  // checkmate (a quicker mate scores higher) or stalemate
    if (pos.halfmove >= 100) return 0;                           // fifty-move rule
    if (depth <= 0) {
        alpha = std::max(alpha, evaluate(pos));  // "stand pat": the side to move may also stop capturing
        if (alpha >= beta) return alpha;
        std::erase_if(moves, [&](Move move) { return !pos.squares[move.to] && !move.promotion; });
    }
    std::ranges::sort(moves, std::greater{}, [&](Move move) { return value(pos.squares[move.to]); });  // big captures first
    for (const Move move : moves) {
        alpha = std::max(alpha, -negamax(play(pos, move), depth - 1, -beta, -alpha, ply + 1));
        if (alpha >= beta) break;  // the opponent will not allow this line
    }
    return alpha;
}

}  // namespace

// added (Task 2): is the side to move in check?
bool in_check(const Position& pos) { return king_attacked(pos, pos.white_to_move); }

// added (Task 2): count the positions `depth` moves ahead (the standard test of a move generator)
std::uint64_t perft(const Position& pos, int depth) {
    if (depth <= 0) return 1;
    const auto moves = legal_moves(pos);
    if (depth == 1) return moves.size();  // the last level only needs the count
    std::uint64_t nodes = 0;
    for (const Move move : moves) nodes += perft(play(pos, move), depth - 1);
    return nodes;
}

// added (Task2): the moves that do not leave your own king attacked
std::vector<Move> legal_moves(const Position& pos) {
    auto moves = pseudo_moves(pos);
    std::erase_if(moves, [&](Move move) { return
king_attacked(play(pos, move), pos.white_to_move); });
    return moves;
}

// added: make a move and return the new position; pos itself is not changed (value semantics)
Position play(const Position& pos, Move move) {
    Position next = pos;
    auto& board = next.squares;
    const char piece = board[move.from];
    const bool pawn = (piece | 32) == 'p';
    next.halfmove = (pawn || board[move.to]) ? 0 : pos.halfmove + 1;
    if (pawn && move.to == pos.en_passant)  // en passant: the captured pawn stands beside the moving pawn
        board[square(file_of(move.to), rank_of(move.from))] = '\0';
    if ((piece | 32) == 'k' && std::abs(move.to - move.from) == 2)  // castling: the rook jumps to the other side of the king
        std::swap(board[move.to > move.from ? move.to + 1 : move.to - 2], board[(move.from + move.to) / 2]);
    board[move.to] = move.promotion ? (pos.white_to_move ? char(move.promotion - 32) : move.promotion) : piece;
    board[move.from] = '\0';
    for (int i = 0; i < 4; ++i)  // castling right i (K, Q, k, q) stays only while that king and rook are still at home
        if (board[i < 2 ? 4 : 60] != (i < 2 ? 'K' : 'k') || board[(i < 2 ? 0 : 56) + (i % 2 ? 0 : 7)] != (i < 2 ? 'R' : 'r'))
            next.castling &= ~(1 << i);
    next.en_passant = (pawn && std::abs(move.to - move.from) == 16) ? (move.from + move.to) / 2 : -1;  // the square a double push skipped
    next.white_to_move = !pos.white_to_move;
    next.key = hash(next);
    return next;
}

// added (Task 3): iterative deepening: search 1 move deep, then 2, 3, ... until the depth limit or the deadline.
// The best move so far stays at the front, so it is searched first and returned when time runs out.
std::optional<Move> best_move(const Game& game, Limits limits) {
    auto moves = legal_moves(game.position);
    if (moves.empty()) return std::nullopt;
    deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(limits.millis);
    for (int depth = 1; depth <= limits.depth; ++depth)
        for (int alpha = -32000; auto& move : moves) {
            const int score = -negamax(play(game.position, move), depth - 1, -32000, -alpha, 1);
            if (std::chrono::steady_clock::now() > deadline) return moves.front();  // this score is unfinished
            if (score > alpha) {
                alpha = score;
                std::swap(move, moves.front());
            }
        }
    return moves.front();
}

Position start_position() {
    Position pos;
    constexpr std::string_view white = "RNBQKBNRPPPPPPPP";
    constexpr std::string_view black = "pppppppprnbqkbnr";
    std::ranges::copy(white, pos.squares.begin());
    std::ranges::copy(black, pos.squares.begin() + square(0, 6));
    return pos;
}

// added: read a FEN string into a Position
Position parse_fen(std::string_view fen) {
    Position pos;
    std::istringstream in{std::string(fen)};
    std::string board, side, castling, ep;
    in >> board >> side >> castling >> ep >> pos.halfmove;  // a missing halfmove field leaves 0
    int sq = 56;                                            // FEN starts at a8
    for (char c : board) {
        if (c == '/') sq -= 16;                             // next rank down, back to file a
        else if (c >= '1' && c <= '8') sq += c - '0';       // that many empty squares
        else pos.squares[sq++] = c;                         // FEN uses the same letters as squares
    }
    pos.white_to_move = side != "b";
    for (char c : castling)
        if (const auto i = std::string_view("KQkq").find(c); i != std::string_view::npos) pos.castling |= 1 << i;
    if (ep.size() == 2) pos.en_passant = square(ep[0] - 'a', ep[1] - '1');
    pos.key = hash(pos);
    return pos;
}

static std::vector<Move> root_moves(const Position& pos) {
    std::vector<Move> moves;
    // Append {from, to} for each pawn push and knight move for the side to move.
    // Pawns start on rank index 1 for White and 6 for Black. Move +1 rank for White, -1 for Black.
    // Check occupancy with piece_on. A double push needs both squares empty.
    // White knights start only on b1 and g1. Black knights start only on b8 and g8.
    // In startpos, the knight on b1 can move to a3 and c3. The knight on g1 can move to f3 and h3.
    // A knight step is a (file, rank) delta (+/-1, +/-2) or (+/-2, +/-1) with independent signs.
    // Check on_board(file, rank) before square(file, rank). Never use a single-number square offset.
    // Return moves without printing. The go perft command prints the root split.
    // Verify 20 moves with course_uci.perft.startpos_depth_1.
    moves = legal_moves(pos);  // added (Task 2): the full legal move list
    (void)pos;
    return moves;
}

std::string to_uci(Move move) {
    std::string text{char('a' + file_of(move.from)), char('1' + rank_of(move.from)),
                     char('a' + file_of(move.to)), char('1' + rank_of(move.to))};
    if (move.promotion) text += move.promotion;
    return text;
}

// added (Task 2): read "startpos [moves ...]" or "fen <FEN> [moves ...]", play the moves and keep the history
Game setup(std::string_view text) {
    std::istringstream in{std::string(text)};
    std::string word, fen;
    in >> word;
    if (word == "fen")
        while (in >> word && word != "moves") fen += word + ' ';
    Game game{parse_fen(fen.empty() ? "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1" : fen), {}};
    while (in >> word) {  // the word "moves" matches no move, so it is skipped
        const auto moves = legal_moves(game.position);
        if (const auto move = std::ranges::find(moves, word, to_uci); move != moves.end()) {
            game.history.push_back(game.position.key);
            game.position = play(game.position, *move);
        }
    }
    return game;
}

std::optional<std::uint64_t> perft(std::string_view position, int depth, std::ostream& out) {
    if (position != "startpos" || depth != 1) {  // added (Task 2): every other position and depth
        const Game game = setup(position);
        std::uint64_t total = 0;
        for (const Move move : legal_moves(game.position)) {  // the root split: each first move and its count
            const auto nodes = perft(play(game.position, move), depth - 1);
            out << to_uci(move) << ": " << nodes << '\n';
            total += nodes;
        }
        return total;
    }
    const auto moves = root_moves(start_position());
    if (moves.empty()) return std::nullopt;  // A bare startpos must have moves.
    for (Move move : moves) out << to_uci(move) << ": 1\n";
    return moves.size();
}

std::string search(std::string_view position, std::string_view limits) {
    // Return a legal UCI move, or "0000" if the position has no legal moves.
    const Game game = setup(position);  // added (Task 3): read "depth N", "movetime T" or the clock, then search
    const bool white = game.position.white_to_move;
    Limits limit;
    int time = 0, increment = 0;
    std::istringstream in{std::string(limits)};
    for (std::string word; in >> word;) {
        int number = 0;
        in >> number;
        if (word == "depth") limit.depth = number;
        if (word == "movetime") limit.millis = number;
        if (word == (white ? "wtime" : "btime")) time = number;
        if (word == (white ? "winc" : "binc")) increment = number;
    }
    if (time) limit.millis = std::min(time / 25 + increment / 2, time / 2);  // about 1/25 of the clock, never more than half
    const auto move = best_move(game, limit);
    return move ? to_uci(*move) : "0000";
}
