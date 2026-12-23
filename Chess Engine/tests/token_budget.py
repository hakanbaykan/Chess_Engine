#!/usr/bin/env python3
"""Token budget and source-rule report for engine/ and ui/.

Counts tokens with clang's raw lexer, the way the assignment does:
  - comments and whitespace are free;
  - a string literal is 1 token, and so is an operator such as >> or ::;
  - #include and #pragma once lines are not counted;
  - every other preprocessor directive (#define, #if, ...) violates a source rule.

Prints "engine: N/4000, ui: M/1500" and warns when a folder is over budget.
With --report, source-rule violations and counter errors also appear as warnings, and the
build can continue. Without --report, source-rule violations or counter errors exit nonzero.
The deadline commit is graded. The script reads files and writes nothing.
"""
import os
import re
import shutil
import subprocess
import sys

BUDGETS = {"engine": 4000, "ui": 1500}
SOURCES = {".h", ".hh", ".hpp", ".hxx", ".inl", ".ipp", ".tpp", ".c", ".cc", ".cpp", ".cxx"}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# One raw token as clang prints it: kind 'spelling' <flags> Loc=<file:line:column>
TOKEN = re.compile(r"^([a-z_0-9]+) '(.*)'\t.*Loc=<.*:(\d+):\d+>$", re.S)
START = re.compile(r"^[a-z_0-9]+ '")
END = re.compile(r"Loc=<.*:\d+:\d+>$")


def find_clang():
    for name in ("clang++-18", "clang++", "clang-18", "clang"):
        path = shutil.which(name)
        if path:
            return path
    sys.exit("token budget: clang was not found")


def raw_tokens(clang, path=None, text=None):
    """(kind, spelling, line) of every raw token, whitespace and comments included."""
    cmd = [clang, "-cc1", "-x", "c++", "-std=c++23", "-dump-raw-tokens", path or "-"]
    run = subprocess.run(cmd, input=None if path else text.encode(), stdin=subprocess.DEVNULL if path else None,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    record = None
    for line in run.stderr.decode("utf-8", "replace").split("\n"):
        if record is None:
            if not START.match(line):
                continue  # a compiler remark, not a token
            record = line
        else:
            record += "\n" + line  # a token that spans lines (whitespace, raw string)
        if END.search(line):
            m = TOKEN.match(record)
            if m:
                yield m.group(1), m.group(2), int(m.group(3))
            record = None


def count(tokens, where, problems):
    """Counted tokens of one file; forbidden directives are added to `problems`."""
    total = 0
    line_start = True    # only whitespace and comments so far on this line
    directive = False    # inside a preprocessor line
    after_hash = False   # the next token names the directive
    pragma_line = 0
    for kind, text, line in tokens:
        if kind == "eof":
            break
        if kind == "unknown" and text.strip() == "":
            if "\n" in text:
                line_start, directive, after_hash, pragma_line = True, False, False, 0
            continue
        if kind == "comment":
            if "\n" in text and directive:
                directive = False
            continue
        if directive:
            if after_hash:
                after_hash = False
                if text == "pragma":
                    pragma_line = line
                elif text != "include":
                    problems.append(f"{where}:{line}: #{text} is not allowed (only #include and #pragma once)")
            elif pragma_line:
                if text != "once":
                    problems.append(f"{where}:{line}: #pragma {text} is not allowed (only #pragma once)")
                pragma_line = 0
            continue
        if kind == "hash" and line_start:
            directive, after_hash = True, True
            continue
        line_start = False
        total += 1
    return total


def self_check(clang):
    sample = "// a comment\nauto b = std::array<int, 64>{};\n"
    got = count(raw_tokens(clang, text=sample), "self-check", [])
    if got != 14:
        sys.exit(f"token budget: the counter is broken ({got} tokens for the 14-token sample; clang: {clang})")


def report(report_only):
    clang = find_clang()
    self_check(clang)
    problems, totals = [], {}
    for folder in BUDGETS:
        totals[folder] = 0
        for base, dirs, files in os.walk(os.path.join(ROOT, folder)):
            dirs.sort()
            for name in sorted(files):
                path = os.path.join(base, name)
                where = os.path.relpath(path, ROOT)
                if os.path.splitext(name)[1].lower() not in SOURCES:
                    problems.append(f"{where}: only C++ source files belong in {folder}/")
                    continue
                n = count(raw_tokens(clang, path=path), where, problems)
                totals[folder] += n
                if "--files" in sys.argv:
                    print(f"{n:6}  {where}")
    print(", ".join(f"{folder}: {totals[folder]}/{BUDGETS[folder]}" for folder in BUDGETS), flush=True)
    for folder, budget in BUDGETS.items():
        over = totals[folder] - budget
        if over > 0:
            unit = "token" if over == 1 else "tokens"
            print(f"warning: {folder}/ is {over} {unit} over its budget. The budget is graded on the deadline commit.")
    for problem in problems:
        print(f"warning: {problem}" if report_only else problem)
    return 1 if problems and not report_only else 0


def main():
    report_only = "--report" in sys.argv
    try:
        return report(report_only)
    except (OSError, SystemExit) as error:
        if not report_only:
            raise
        print(f"warning: {error}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
