"""Find related definitions, uses and tests, and check direct cross-module Python calls."""

import ast
import keyword
import re
import warnings
from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.changes import File, Line
from app.checks import finding
from app.repository import Coverage, Reference, Snapshot, postimage
from app.schemas import Issue

IDENT = re.compile(r"\b[A-Za-z_]\w{2,}\b")
DEFINITION = re.compile(r"\b(?:def|class|function|interface|type|const|enum)\s+([A-Za-z_]\w*)")
STOP = set(keyword.kwlist) | {
    "const",
    "let",
    "var",
    "function",
    "this",
    "import",
    "from",
    "export",
    "return",
    "async",
    "await",
    "true",
    "false",
    "null",
    "undefined",
    "any",
    "string",
    "number",
    "void",
    "new",
    "self",
    "str",
    "int",
    "bool",
    "list",
    "dict",
    "None",
}
PRIVATE = re.compile(
    r"password|secret|token|api[_-]?key|authorization|private key|bearer |://[^/\s]+@", re.IGNORECASE
)
MAX_REFERENCES = 12


@dataclass
class Context:
    coverage: Coverage
    excerpts: list[dict]
    local_files: list[File]
    issues: list[Issue]


def _imports(tree: ast.Module, path: str, modules: dict[str, list[str]]):
    """Only resolve unique import targets inside this snapshot."""
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        module = node.module.replace(".", "/")
        if node.level:
            parents = PurePosixPath(path).parents
            if node.level > len(parents):
                continue
            module = str(parents[node.level - 1] / module)
        matches = modules.get(module, [])
        if node.level:
            matches = [p for p in matches if p in (module + ".py", module + "/__init__.py")]
        if len(matches) == 1:
            for alias in node.names:
                yield alias.asname or alias.name, matches[0], alias.name


def _contracts(sources: dict[str, str], changed: dict[str, dict[int, Line]], files: dict[str, File]):
    """Check direct calls only. Never import, evaluate or run the reviewed program."""
    if not any(p.endswith(".py") for p in changed):
        return
    trees = {}
    for path, text in sources.items():
        if path.endswith(".py"):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", SyntaxWarning)
                    trees[path] = ast.parse(text)
            except (SyntaxError, RecursionError, ValueError):
                continue

    definitions = {}
    for path, tree in trees.items():
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.decorator_list:
                key = path, node.name
                definitions[key] = node if key not in definitions else None

    modules = defaultdict(list)
    for path in trees:
        parts = path.removesuffix(".py").removesuffix("/__init__").split("/")
        for index in range(len(parts)):
            modules["/".join(parts[index:])].append(path)
    for path, tree in trees.items():
        imports = {
            name: (target, symbol)
            for name, target, symbol in _imports(tree, path, modules)
            if target != path and (path in changed or target in changed)
        }
        if not imports:
            continue
        # Skip aliases with local bindings that could shadow the import.
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                imports.pop(node.id, None)
            elif isinstance(node, ast.arg):
                imports.pop(node.arg, None)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                imports.pop(node.name, None)
        for call in ast.walk(tree):
            if (
                not isinstance(call, ast.Call)
                or not isinstance(call.func, ast.Name)
                or call.func.id not in imports
                or call.keywords
                or any(isinstance(a, ast.Starred) for a in call.args)
            ):
                continue
            target, name = imports[call.func.id]
            fn = definitions.get((target, name))
            if not fn:
                continue
            args = fn.args
            maximum = len(args.posonlyargs) + len(args.args)
            minimum = maximum - len(args.defaults)
            supplied = len(call.args)
            if supplied >= minimum and (args.vararg or supplied <= maximum):
                continue
            row = changed.get(path, {}).get(call.lineno)
            owner = path
            if not row:
                owner = target
                row = next(
                    (
                        line
                        for n, line in changed.get(target, {}).items()
                        if fn.lineno <= n < fn.body[0].lineno
                    ),
                    None,
                )
            if row:
                expected = (
                    f"at least {minimum}"
                    if args.vararg
                    else (str(minimum) if minimum == maximum else f"{minimum} to {maximum}")
                )
                issue = finding(
                    files[owner],
                    row,
                    "python-call-arity",
                    "high",
                    "correctness",
                    "Call does not match the function signature",
                    f"{path}:{call.lineno} passes {supplied} positional arguments to {name}. "
                    f"The definition at {target}:{fn.lineno} expects {expected}.",
                    "Update the caller and definition together, or preserve the previous call signature.",
                )
                yield (
                    issue,
                    Reference(
                        path=target if owner == path else path,
                        line=fn.lineno if owner == path else call.lineno,
                        reason="Definition" if owner == path else "Caller",
                    ),
                )


def _related(sources, files):
    symbols = defaultdict(lambda: (set(), set()))
    for f in files:
        names, declarations = symbols[f.language == "python"]
        for row in (r for h in f.hunks for r in h if r.reviewable):
            names.update(IDENT.findall(row.text))
            declarations.update(DEFINITION.findall(row.text))
            if len(names) >= 300:
                break
        names -= STOP
    candidates = []
    touched = {f.path for f in files}
    for path, text in sources.items():
        names, declarations = symbols[path.endswith((".py", ".pyi"))]
        if path in touched or not (names or declarations):
            continue
        test = bool(re.search(r"(^|[./_])(tests?|spec)([./_]|$)", path))
        best = None
        for n, line in enumerate(text.split("\n"), 1):
            if len(line) > 600 or not line.strip() or line.lstrip().startswith(("#", "//", "/*")):
                continue
            defs = names.intersection(DEFINITION.findall(line))
            uses = declarations.intersection(IDENT.findall(line))
            if not defs and not uses:
                continue
            is_call = any(re.search(r"\b" + re.escape(name) + r"\s*\(", line) for name in uses)
            score = (4 if defs else 2) + int(test) + len(uses) + len(defs) + int(is_call)
            reason = "Test" if test else "Definition" if defs else "Reference"
            if not best or score > best[0]:
                best = score, Reference(path=path, line=n, reason=reason)
        if best:
            candidates.append(best)
    return [ref for _, ref in sorted(candidates, key=lambda item: (-item[0], item[1].path))]


def build_context(files: list[File], snapshot: Snapshot) -> Context:
    sources = snapshot.sources.copy()
    local_files, refs, issues = [], [], []
    changed = {}
    file_map = {file.path: file for file in files}
    for file in files:
        whole = postimage(file, sources.get(file.path))
        if not whole:
            # A stale preimage would produce misleading cross-file diagnostics.
            sources.pop(file.path, None)
            local_files.append(file)
            continue
        changed[file.path] = {row.new: row for row in whole if row.reviewable}
        sources[file.path] = "\n".join(r.text for r in whole)
        local_files.append(file.model_copy(update={"hunks": [whole]}))

    seen = set()
    for issue, ref in _contracts(sources, changed, file_map):
        key = issue.position, issue.rule
        if key not in seen:
            issues.append(issue)
            refs.append(ref)
            seen.add(key)
    refs.extend(_related(sources, files))
    refs.extend(
        Reference(path=p, line=min(rows), reason="Surrounding code") for p, rows in changed.items()
    )
    selected, excerpts = [], []
    visited = set()
    for ref in refs:
        if ref.path in visited or len(selected) >= MAX_REFERENCES:
            continue
        visited.add(ref.path)
        selected.append(ref)
        lines = sources[ref.path].split("\n")
        start = max(0, ref.line - 5)
        excerpt = ["[redacted]" if PRIVATE.search(s) else s[:200] for s in lines[start : ref.line + 5]]
        excerpts.append({**ref.model_dump(), "start_line": start + 1, "text": "\n".join(excerpt)[:1200]})
    info = Coverage(
        revision=snapshot.revision,
        indexed=len(snapshot.sources),
        omitted=snapshot.omitted,
        expanded=len(changed),
        references=selected,
    )
    return Context(info, excerpts, local_files, issues)
