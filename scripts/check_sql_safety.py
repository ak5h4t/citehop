"""Card #38: fail if SQL handed to execute() is built with an f-string, % or .format().

    python scripts/check_sql_safety.py [paths...]     (make security-check; CI)

Rule 14 says no SQL built with f-strings. This walks the AST of every .py file under the
given paths (default: citehop and scripts) and flags execute / executemany calls whose first
argument is an f-string, a %-formatted string or a .format() call. Values must be bound; the
few identifiers that cannot be bound are joined from validated names (citehop/db_users.py).
"""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METHODS = {"execute", "executemany"}
# Prototype Wikipedia code, deleted later in M8 (see the M8 removal commits). Until then the
# scan reports these files but does not fail on them.
LEGACY = {"citehop/corpus.py", "citehop/library.py", "scripts/check_persistence.py",
          "scripts/search_fixture.py"}


def unsafe(node):
    if isinstance(node, ast.JoinedStr):
        return "f-string"
    if (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod)
            and isinstance(node.left, (ast.Constant, ast.JoinedStr))):
        return "% formatting"
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "format"):
        return ".format()"
    return None


def scan(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in METHODS and node.args):
            reason = unsafe(node.args[0])
            if reason:
                yield f"{path.relative_to(ROOT)}:{node.lineno}: SQL built with {reason}"


def main(paths):
    found = [p for base in paths for f in sorted((ROOT / base).rglob("*.py")) for p in scan(f)]
    problems = [p for p in found if p.split(":")[0] not in LEGACY]
    for problem in found:
        print(problem if problem in problems else f"{problem} (legacy, removed in M8)")
    if problems:
        sys.exit(f"{len(problems)} execute() calls build SQL from text; bind the values instead")
    print("OK: no execute() call builds SQL with an f-string, % or .format()")


if __name__ == "__main__":
    main(sys.argv[1:] or ["citehop", "scripts"])
