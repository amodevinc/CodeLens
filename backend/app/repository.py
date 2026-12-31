"""Bounded source snapshots. Paths in a review are labels, never filesystem inputs."""

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from pydantic import BaseModel

from app.changes import EXTENSIONS, File, InvalidChange, Line, normalize

MAX_FILES = 2000
MAX_BYTES = 8 * 1024 * 1024
MAX_FILE = 128 * 1024
EXCLUDE = {
    "node_modules",
    "dist",
    "build",
    "coverage",
    "vendor",
    "target",
    "venv",
    "__pycache__",
    "generated",
    "third_party",
    "site-packages",
}
SENSITIVE = re.compile(
    r"(^|[./_-])(secrets?|credentials?|private[-_]?key|tokens?|passwords?|env)([./_-]|$)", re.IGNORECASE
)


def allowed(path: str) -> bool:
    parts = path.split("/")
    return (
        0 < len(path) <= 350
        and len(parts) <= 30
        and path.isprintable()
        and "\\" not in path
        and ":" not in path
        and not any(not p or p.startswith(".") or p.lower() in EXCLUDE for p in parts)
        and PurePosixPath(path).suffix[1:] in EXTENSIONS
        and not path.endswith((".min.js", ".generated.ts", ".bundle.js"))
        and not SENSITIVE.search(path)
    )


@dataclass
class Snapshot:
    sources: dict[str, str] = field(default_factory=dict)
    revision: str | None = None
    omitted: int = 0

    @classmethod
    def uploaded(cls, sources: dict[str, str]) -> "Snapshot":
        total = 0
        if len(sources) > MAX_FILES:
            raise InvalidChange("Attach at most 2,000 source files.")
        for path, text in sources.items():
            size = len(text.encode())
            total += size
            if not allowed(path) or size > MAX_FILE or "\x00" in text or total > MAX_BYTES:
                raise InvalidChange("Check repository paths, file types and the 8 MiB upload limit.")
        return cls({path: normalize(text) for path, text in sources.items()})


def git_snapshot(repo: Path, revision: str = "HEAD") -> Snapshot:
    """Read only regular blobs in a specific Git tree, never working files or symlinks."""

    def git(*args, data=None):
        try:
            return subprocess.run(
                ["git", "-C", str(repo), *args],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=30,
                check=True,
            ).stdout
        except (subprocess.SubprocessError, OSError) as exc:
            raise InvalidChange("Cannot read this repository revision. Check the path and ref.") from exc

    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    snapshot = Snapshot(revision=commit)
    selected = []
    size = 0
    for item in git("ls-tree", "--full-tree", "-rlz", commit).split(b"\x00"):
        if not item:
            continue
        meta, raw = item.split(b"\t", 1)
        mode, kind, oid, length = meta.split()
        path = raw.decode("utf-8", errors="surrogateescape")
        if mode not in (b"100644", b"100755") or kind != b"blob" or not allowed(path):
            continue
        length = int(length)
        if length > MAX_FILE or size + length > MAX_BYTES or len(selected) >= MAX_FILES:
            snapshot.omitted += 1
            continue
        selected.append((path, oid))
        size += length

    if selected:
        output = git("cat-file", "--batch", data=b"".join(oid + b"\n" for _, oid in selected))
        start = 0
        for path, oid in selected:
            end = output.index(b"\n", start)
            actual, kind, length = output[start:end].split()
            if actual != oid or kind != b"blob":
                raise InvalidChange("Unable to read the source snapshot.")
            start = end + 1 + int(length)
            try:
                text = output[end + 1 : start].decode("utf-8")
                if "\x00" in text:
                    raise UnicodeError
                snapshot.sources[path] = normalize(text)
            except UnicodeError:
                snapshot.omitted += 1
            start += 1
    return snapshot


class Reference(BaseModel):
    path: str
    line: int
    reason: str


class Coverage(BaseModel):
    revision: str | None
    indexed: int
    omitted: int
    expanded: int
    references: list[Reference]


def postimage(file: File, source: str | None) -> list[Line] | None:
    """Accept an exact match on either side. Never guess offsets on a stale checkout."""
    if not allowed(file.path):
        return None
    original = source.split("\n") if source is not None else []
    if original and original[-1] == "":
        original.pop()
    changes = [row for h in file.hunks for row in h]
    if not any(row.reviewable for row in changes):
        return None
    new_rows = {row.new: row for row in changes if row.new}
    current = original.copy()
    already_applied = all(n <= len(original) and original[n - 1] == r.text for n, r in new_rows.items())
    shift = 0
    for hunk in [] if already_applied else file.hunks:
        old = [r for r in hunk if r.old]
        new = [r for r in hunk if r.new]
        if not old and not new:
            continue
        offset = old[0].old - 1 + shift if old else new[0].new - 1
        if (
            offset < 0
            or offset > len(current)
            or (new and new[0].new != offset + 1)
            or current[offset : offset + len(old)] != [r.text for r in old]
        ):
            current = original
            break
        current[offset : offset + len(old)] = [r.text for r in new]
        shift += len(new) - len(old)

    if not all(n <= len(current) and current[n - 1] == r.text for n, r in new_rows.items()):
        return None
    return [
        new_rows.get(n) or Line(position=0, old=None, new=n, kind="context", text=text)
        for n, text in enumerate(current, 1)
    ]
