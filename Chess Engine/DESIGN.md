# Design

- Engine: chess.cpp / chess.h 
- Board(gui): ui.cpp

## Position and legal moves

- Position (engine/chess.h) keeps the template's 64square board, zobrizt key info and adds castling , en passant rules along with halfmove clock 
- Play(pos, move) returns new *Position 
- pseudo-moves() lists all moves (such as possible moves of knight, king and pawn from constexpr table)
- legal_moves() removes the moves that leaves the king in check

**All 14 course peft passes the tests 
**Startpos perft 5 gives 4865609 nodes in 0.7 sec.

## Search and evaluation

- best_move() uses iterative deepening algorithm that combines the adventages of both depth first search and breadth first search to determine best move
> keeps trying different capture opportunities at the end of turn 
> checks if the move is legal 
> tries to get most point by losing least
> searches one move deeper when in check
> avoids draws by repeating moves

- evaluate() counts points and value of pieces in hot spots

- Clock a move gets the 1/25 of the remaining time + increment /2
> every node checks a deadline and stops accordingly 

**All 21 course passes the tests 

**Against stockfish (win/draw/lose);
>1320 elo 12/2/2
>1470 elo 4/0/6
>1620 elo 5/0/6
(0.1s per move, 37 games sample )

Used Features:
'constexpr', 'static_assert' , 'arrays', structured bindings , 'std::optional',
'std::ranges', 'std::erase_if' ,'chrono'

## Trade-offs and contributions

- We kept supplied char board 
> Slower
> Avoided possible merge problems , simpler

- Browser board replays the game as UCI text with setup()
> Less coding needed since browser and engine shares same rules , easier to debug
> Longer games makes it harder for gui to draw new state of the board since it replays all

- Budget trade-offs;
**Cuts;
> Transposition tables
> Piece-square tables
> secondry evaluator
to ensure we are under token limits
862/1500 board, 4347/4000 engine (with in %10 tolarance)

**Contributions**: 
Team Members: Hakan Baykan, Ata Toygar Ari and Arda Sadikoglu
Ai assistance: Qwen3.5 9B used in this project for building

**References**: 
chessprograming.org (chess programming wiki) for the idea of zobrist hashing 
stockfishchess for testing purposes
