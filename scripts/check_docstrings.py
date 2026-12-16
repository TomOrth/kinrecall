"""Check Google-style docstring coverage for the KinRecall Python code.

Run from the repo root:

    python3 scripts/check_docstrings.py            # report and exit nonzero on gaps
    python3 scripts/check_docstrings.py --report   # list missing docstrings with signatures
    python3 scripts/check_docstrings.py --no-logic-change
        # also prove the working tree only changed docstrings vs HEAD

Coverage rules: every module in `backend/app`, every class and every
non-dunder function or method there carries a docstring. Test functions
(`test_*`) and eval scorer scripts are exempt from the per-function rule;
test modules and test helpers still need a docstring.

Format rules: the summary line ends with a period, section headers come from
the Google set, and an `Args:` section documents every parameter.
"""

from __future__ import annotations

import argparse
import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = ROOT / "backend" / "app"
TEST_ROOT = ROOT / "backend" / "tests"
EVAL_GLOBS = ("eval", "eval-unseen", "eval-unseen-2", "eval-unseen-3",
              "eval-clinvar-pilot", "eval-clinvar-expanded")

GOOGLE_SECTIONS = {
    "Args", "Arguments", "Returns", "Yields", "Raises", "Attributes",
    "Example", "Examples", "Note", "Notes", "Warns", "Warning", "Warnings",
    "See Also", "References", "Todo",
}

#: Section headers other Python docstring styles use that Google style rejects.
NON_GOOGLE_SECTIONS = {
    "Parameters", "Params", "Param", "Arg", "Keyword Args", "Keyword Arguments",
    "Return", "Yields", "Other Parameters",
}


def target_files() -> list[tuple[Path, bool]]:
    """Return `(path, strict)` pairs: strict files need every def documented."""
    files: list[tuple[Path, bool]] = []
    for path in sorted(APP_ROOT.rglob("*.py")):
        files.append((path, True))
    for path in sorted(TEST_ROOT.rglob("*.py")):
        files.append((path, False))
    for name in EVAL_GLOBS:
        for path in sorted((ROOT / name).glob("*.py")):
            files.append((path, False))
    return files


def is_dunder(name: str) -> bool:
    return name.startswith("__") and name.endswith("__")


def needs_docstring(node: ast.AST, strict: bool) -> bool:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if is_dunder(node.name):
            return False
        if not strict and node.name.startswith("test_"):
            return False
        return True
    return isinstance(node, ast.ClassDef)


def params_of(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    args = node.args
    names = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
    if args.vararg:
        names.append(f"*{args.vararg.arg}")
    if args.kwarg:
        names.append(f"**{args.kwarg.arg}")
    return [n for n in names if n not in ("self", "cls")]


def section_body(doc: str, name: str) -> str | None:
    lines = doc.splitlines()
    for i, line in enumerate(lines):
        if line.strip() in (f"{name}:",):
            indent = len(line) - len(line.lstrip())
            body: list[str] = []
            for follow in lines[i + 1:]:
                if follow.strip() and len(follow) - len(follow.lstrip()) <= indent:
                    break
                body.append(follow)
            return "\n".join(body)
    return None


def check_docstring(node: ast.AST, label: str, problems: list[str]) -> None:
    doc = ast.get_docstring(node)
    if doc is None:
        return
    summary = doc.strip().splitlines()[0].strip()
    if not summary.endswith("."):
        problems.append(f"{label}: summary line does not end with a period")
    lines = doc.splitlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.endswith(":") or not stripped[:-1].replace(" ", "").isalpha():
            continue
        word = stripped[:-1]
        if word in GOOGLE_SECTIONS:
            continue
        if word not in NON_GOOGLE_SECTIONS:
            continue
        indent = len(line) - len(line.lstrip())
        following = lines[i + 1] if i + 1 < len(lines) else ""
        if following.strip() and len(following) - len(following.lstrip()) > indent:
            problems.append(f"{label}: non-Google section header {word!r}")
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        body = section_body(doc, "Args") or section_body(doc, "Arguments")
        if body is not None:
            documented = {
                line.strip().split(" (")[0].split(":")[0].strip()
                for line in body.splitlines() if line.strip()
            }
            for param in params_of(node):
                if param not in documented:
                    problems.append(f"{label}: Args missing {param!r}")


def check_file(path: Path, strict: bool) -> tuple[list[str], list[str]]:
    """Return `(gaps, problems)` for one file."""
    source = path.read_text(encoding="utf-8")
    rel = path.relative_to(ROOT)
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [], [f"{rel}: cannot parse: {error}"]
    gaps: list[str] = []
    problems: list[str] = []
    if source.strip() and ast.get_docstring(tree) is None:
        gaps.append(f"{rel}: module")
    else:
        check_docstring(tree, f"{rel}: module", problems)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if not needs_docstring(node, strict):
            continue
        label = f"{rel}:{node.lineno}:{node.name}"
        if ast.get_docstring(node) is None:
            gaps.append(label)
        else:
            check_docstring(node, label, problems)
    return gaps, problems


def strip_docstrings(node: ast.AST) -> ast.AST:
    """Drop docstrings from a module AST so code can be compared."""
    for parent in ast.walk(node):
        for field in ("body",):
            body = getattr(parent, field, None)
            if isinstance(body, list) and body:
                first = body[0]
                if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                        and isinstance(first.value.value, str)):
                    body.pop(0)
    return node


def logic_changes() -> list[str]:
    """Compare ASTs without docstrings between HEAD and the working tree."""
    changed: list[str] = []
    tracked = subprocess.run(
        ["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    for name in tracked:
        path = ROOT / name
        if not path.exists():
            changed.append(f"{name}: deleted")
            continue
        base = subprocess.run(
            ["git", "show", f"HEAD:{name}"], cwd=ROOT, capture_output=True, text=True
        )
        if base.returncode != 0:
            changed.append(f"{name}: not in HEAD")
            continue
        before = strip_docstrings(ast.parse(base.stdout))
        after = strip_docstrings(ast.parse(path.read_text(encoding="utf-8")))
        if ast.dump(before) != ast.dump(after):
            changed.append(f"{name}: code changed beyond docstrings")
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="list gaps with signatures")
    parser.add_argument("--no-logic-change", action="store_true",
                        help="verify working tree changed only docstrings vs HEAD")
    args = parser.parse_args()

    all_gaps: list[str] = []
    all_problems: list[str] = []
    for path, strict in target_files():
        gaps, problems = check_file(path, strict)
        all_gaps.extend(gaps)
        all_problems.extend(problems)

    if args.report:
        for gap in all_gaps:
            print(gap)
    else:
        for problem in all_problems:
            print(f"FORMAT {problem}")
        for gap in all_gaps:
            print(f"MISSING {gap}")
    print(f"\n{len(all_gaps)} missing docstrings, {len(all_problems)} format problems")

    if args.no_logic_change:
        changed = logic_changes()
        for entry in changed:
            print(f"LOGIC {entry}")
        print(f"{len(changed)} files changed beyond docstrings")
        if changed:
            return 1
    return 1 if (all_gaps or all_problems) else 0


if __name__ == "__main__":
    sys.exit(main())
