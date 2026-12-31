"""Local diagnostics. Submitted text is data, never a program or a filesystem path."""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tokenize
from pathlib import Path
from textwrap import dedent

import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Language, Parser

from app.changes import File, InvalidChange, Line
from app.schemas import Issue

LANGUAGES = {
    "javascript": Language(tree_sitter_javascript.language()),
    "typescript": Language(tree_sitter_typescript.language_typescript()),
    "tsx": Language(tree_sitter_typescript.language_tsx()),
}

PYTHON_RULES = {
    "B006": (
        "high",
        "correctness",
        "Mutable default argument",
        "The same object is reused on every call. Use None as the default and create a fresh value inside the function.",
    ),
    "B023": (
        "medium",
        "correctness",
        "Loop variable captured by a closure",
        "Bind the variable in the function parameters so each iteration keeps its own value.",
    ),
    "E722": (
        "high",
        "error-handling",
        "Bare except hides failures",
        "Catch only the exceptions you can handle. Leave interrupts and unexpected errors visible.",
    ),
    "BLE001": (
        "medium",
        "error-handling",
        "Overly broad exception handler",
        "Catch the specific failures you expect, or re-raise unexpected exceptions.",
    ),
    "F601": (
        "high",
        "correctness",
        "Duplicate dictionary key",
        "Keep a single entry for this key. The later value overwrites the first.",
    ),
    "F632": (
        "medium",
        "correctness",
        "Identity check against a literal",
        "Use == or != to compare values instead of object identity.",
    ),
    "T201": (
        "low",
        "logging",
        "Print statement",
        "If this is a service, send diagnostic output through its logger.",
    ),
    "S307": (
        "high",
        "security",
        "Dynamic evaluation",
        "Parse the expected data format explicitly. Use json.loads for JSON.",
    ),
    "S102": (
        "high",
        "security",
        "Dynamic code execution",
        "Replace executable input with an explicit mapping of allowed operations.",
    ),
    "FIX001": (
        "low",
        "maintenance",
        "Unresolved FIXME",
        "Resolve this note or link to a tracked issue.",
    ),
    "FIX002": ("low", "maintenance", "Unresolved TODO", "Resolve this note or link to a tracked issue."),
    "FIX003": ("low", "maintenance", "Unresolved XXX", "Resolve this note or link to a tracked issue."),
}
SECRET_NAME = re.compile(r"(?:^|_)(?:password|secret|api_?key|token)$", re.IGNORECASE)
RUFF = shutil.which("ruff", path=str(Path(sys.executable).parent)) or "ruff"


def finding(
    file: File, line: Line, rule, severity, category, title, message, suggestion, replacement=None
):
    return Issue(
        path=file.path,
        line=line.new,
        position=line.position,
        rule=rule,
        severity=severity,
        category=category,
        title=title,
        message=message,
        suggestion=suggestion,
        replacement=replacement,
    )


def credential(file, row):
    return finding(
        file,
        row,
        "literal-secret",
        "high",
        "security",
        "Possible hardcoded credential",
        "A credential-like name is assigned a literal string.",
        "Load it from a secret store. Rotate the value if it was a real credential.",
    )


def python_checks(file, lines, partial):
    code = dedent("\n".join(line.text for line in lines))
    # Ruff cannot parse a handler if its try block falls outside the hunk.
    if partial and re.match(r"\s*except\b", code):
        code = "try: pass\n" + code
        lines = [None, *lines]
    result = subprocess.run(
        [
            RUFF,
            "check",
            "--isolated",
            "--no-cache",
            "--ignore-noqa",
            "--output-format",
            "json",
            "--select",
            ",".join(PYTHON_RULES),
            "-",
        ],
        env={k: v for k, v in os.environ.items() if k in {"PATH", "SYSTEMROOT", "LANG", "TMPDIR"}},
        input=code,
        text=True,
        capture_output=True,
        timeout=3,
        check=False,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError("Python checks unavailable")
    for problem in json.loads(result.stdout):
        index = problem["location"]["row"] - 1
        row = lines[index] if 0 <= index < len(lines) else None
        if row is None or not row.reviewable:
            continue
        rule = problem["code"]
        if rule == "invalid-syntax":
            if not partial:
                yield finding(
                    file,
                    row,
                    rule,
                    "high",
                    "syntax",
                    "Invalid Python",
                    problem["message"],
                    "Correct the syntax and run the review again.",
                )
                break
            continue
        if rule in PYTHON_RULES:
            severity, category, title, fix = PYTHON_RULES[rule]
            yield finding(file, row, rule, severity, category, title, problem["message"], fix)

    # Tokenize even incomplete hunks. Ignore examples inside strings and comments.
    previous = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(code).readline):
            if (
                token.type == tokenize.STRING
                and len(previous) == 2
                and previous[1] == "="
                and SECRET_NAME.search(previous[0])
                and token.string not in ("''", '""')
            ):
                row = lines[token.start[0] - 1]
                if row and row.reviewable:
                    yield credential(file, row)
            previous = [*previous[-1:], token.string]
    except (tokenize.TokenError, IndentationError):
        pass


def javascript_checks(file, lines, partial):
    code = "\n".join(line.text for line in lines).encode()
    tree = Parser(LANGUAGES[file.language]).parse(code)
    nodes = [tree.root_node]
    syntax_reported = False
    while nodes:
        node = nodes.pop()
        nodes.extend(reversed(node.named_children))
        row = lines[node.start_point.row]
        if not row.reviewable:
            continue
        field = node.child_by_field_name
        if node.is_error and not partial and not syntax_reported:
            syntax_reported = True
            yield finding(
                file,
                row,
                "parse-error",
                "high",
                "syntax",
                "Unexpected syntax",
                "The parser could not read this expression.",
                "Check the surrounding syntax and delimiters.",
            )
        elif node.type == "debugger_statement":
            yield finding(
                file,
                row,
                "no-debugger",
                "low",
                "maintenance",
                "Debugger statement",
                "Execution can pause here with developer tools open.",
                "Remove the breakpoint before shipping.",
            )
        elif node.type == "variable_declarator" and field("name") and field("value"):
            if (
                SECRET_NAME.search(field("name").text.decode())
                and field("value").type == "string"
                and len(field("value").text) > 2
            ):
                yield credential(file, row)
        elif node.type == "call_expression" and field("function"):
            fn = field("function")
            if fn.text == b"eval":
                yield finding(
                    file,
                    row,
                    "no-eval",
                    "high",
                    "security",
                    "Dynamic evaluation",
                    "eval treats its argument as executable code.",
                    "Use JSON.parse for JSON or a typed parser.",
                )
            elif fn.type == "member_expression" and field("arguments"):
                prop = fn.child_by_field_name("property")
                args = field("arguments").named_children
                if (
                    prop
                    and prop.text == b"forEach"
                    and args
                    and args[0].type in ("arrow_function", "function_expression")
                    and args[0].children[0].type == "async"
                ):
                    yield finding(
                        file,
                        row,
                        "async-for-each",
                        "high",
                        "correctness",
                        "Unawaited async callback",
                        "Array.forEach ignores returned promises. The caller can finish before the work does.",
                        "Use await Promise.all(items.map(...)) or a for…of loop with await for sequential work.",
                    )
        elif node.type == "binary_expression" and field("operator"):
            operator = field("operator").text
            left, right = field("left"), field("right")
            if not left or not right or operator not in (b"==", b"!=", b"===", b"!=="):
                continue
            if not any(n.text in (b"NaN", b"Number.NaN") for n in (left, right)):
                continue
            other = right if left.text in (b"NaN", b"Number.NaN") else left
            replacement = None
            if node.start_point.row == node.end_point.row:
                # Tree-sitter columns are byte offsets, even for Unicode identifiers.
                test = (
                    (b"!" if operator.startswith(b"!") else b"") + b"Number.isNaN(" + other.text + b")"
                )
                source = row.text.encode()
                replacement = (
                    source[: node.start_point.column] + test + source[node.end_point.column :]
                ).decode()
            yield finding(
                file,
                row,
                "use-isnan",
                "high",
                "correctness",
                "Invalid NaN comparison",
                "NaN is unequal to every value, including itself. This condition always gives the same result.",
                "Use Number.isNaN to test the value without coercing it.",
                replacement,
            )


def local_checks(files: list[File]) -> tuple[list[Issue], list[str]]:
    issues, warnings = [], set()
    for file in files:
        if not any(row.reviewable for h in file.hunks for row in h):
            continue
        if file.language == "python":
            check = python_checks
        elif file.language in LANGUAGES:
            check = javascript_checks
        else:
            warnings.add("Local checks cover Python, JavaScript and TypeScript only.")
            continue
        for hunk in file.hunks:
            lines = [row for row in hunk if row.new is not None]
            if not any(row.reviewable for row in lines):
                continue
            try:
                issues.extend(check(file, lines, lines[0].kind != "source"))
            except (OSError, subprocess.TimeoutExpired, RuntimeError, json.JSONDecodeError) as exc:
                raise InvalidChange(
                    "Local analysis failed. Check the installation or try a smaller patch."
                ) from exc
            for row in lines:
                if row.reviewable and len(row.text) > 120:
                    issues.append(
                        finding(
                            file,
                            row,
                            "line-length",
                            "low",
                            "style",
                            "Long line",
                            f"This line has {len(row.text)} characters.",
                            "Wrap it at 120 characters.",
                        )
                    )
    return issues, sorted(warnings)
