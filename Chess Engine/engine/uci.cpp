#include "chess.h"

#include <istream>
#include <ostream>
#include <sstream>

namespace {

void go(const std::string& position, std::istringstream& in, std::ostream& out) {
    std::string word;
    if (in >> word && word == "perft") {
        int depth;
        if (!(in >> depth) || depth < 0) out << "info string expected a nonnegative perft depth\n";
        else if (const auto nodes = perft(position, depth, out)) out << "Nodes searched: " << *nodes << '\n';
        else out << "info string cs321-starter perft\nNodes searched: 0\n";
        return;
    }
    std::string rest;
    std::getline(in, rest);
    const auto move = search(position, word + rest);
    if (move.empty()) out << "info string cs321-starter search\nbestmove 0000\n";
    else out << "bestmove " << move << '\n';
}

}  // namespace

void uci_loop(std::istream& in, std::ostream& out) {
    std::string position = "startpos";
    for (std::string line; std::getline(in, line);) {
        std::istringstream command(line);
        std::string word;
        command >> word;
        if (word == "quit") break;
        if (word == "uci") out << "id name CS321 Engine\nid author Hakan Baykan, Ata Toygar Ari, Arda Sadikoglu\nuciok\n";
        else if (word == "isready") out << "readyok\n";
        else if (word == "ucinewgame") position = "startpos";
        else if (word == "position") std::getline(command >> std::ws, position);
        else if (word == "go") go(position, command, out);
        out.flush();
    }
}
