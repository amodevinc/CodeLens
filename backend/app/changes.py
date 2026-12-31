"""Map a pasted source line to a stable position in the original submission."""

from typing import Literal

from pydantic import BaseModel
from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

EXTENSIONS = {
    "py": "python",
    "pyi": "python",
    "js": "javascript",
    "mjs": "javascript",
    "cjs": "javascript",
    "jsx": "javascript",
    "ts": "typescript",
    "tsx": "tsx",
    "mts": "typescript",
    "cts": "typescript",
}
SNIPPETS = {"python": "snippet.py", "javascript": "snippet.js", "typescript": "snippet.ts"}
MAX_SIZE = 100_000


class Line(BaseModel):
    # Position is one-based in the input, including any patch headers.
    position: int
    old: int | None
    new: int | None
    kind: Literal["added", "removed", "context", "source"]
    text: str

    @property
    def reviewable(self):
        return self.kind in ("added", "source") and bool(self.text.strip())


class File(BaseModel):
    path: str
    language: str
    hunks: list[list[Line]]


class InvalidChange(ValueError):
    pass


def normalize(code: str) -> str:
    return code.replace("\r\n", "\n").replace("\r", "\n")


def parse_change(code: str, language: str) -> list[File]:
    if not code.strip() or "\x00" in code or len(code) > MAX_SIZE:
        raise InvalidChange("Provide non-empty text up to 100,000 characters.")
    if code.count("\n") + int(not code.endswith("\n")) > 5000:
        raise InvalidChange("Split this review into parts of at most 5,000 lines.")
    if language != "diff":
        lines = code.split("\n")
        if lines[-1] == "":
            lines.pop()
        return [
            File(
                path=SNIPPETS.get(language, "snippet"),
                language=language,
                hunks=[
                    [
                        Line(position=i, old=None, new=i, kind="source", text=text)
                        for i, text in enumerate(lines, start=1)
                    ]
                ],
            )
        ]

    try:
        patches = PatchSet.from_string(code)
    except (UnidiffParseError, ValueError, IndexError, UnboundLocalError) as exc:
        raise InvalidChange(
            "Invalid patch. Include complete file and hunk headers from git diff."
        ) from exc

    if len(patches) > 30 or sum(map(len, patches)) > 80:
        raise InvalidChange("Split this diff into at most 30 files and 80 hunks per review.")
    files = []
    positions = set()
    for patch in patches:
        if not patch:
            continue  # binary or rename-only
        hunks = []
        last_target = 0
        for hunk in patch:
            rows = []
            for row in hunk:
                if row.diff_line_no is None or row.line_type not in ("+", "-", " "):
                    continue
                if row.source_line_no is not None and not 1 <= row.source_line_no <= 2**31 - 1:
                    raise InvalidChange("Check the source line numbers in the patch.")
                if row.target_line_no is not None:
                    if not last_target < row.target_line_no <= 2**31 - 1:
                        raise InvalidChange("Check the hunk order and target line numbers.")
                    last_target = row.target_line_no
                positions.add(row.diff_line_no)
                rows.append(
                    Line(
                        position=row.diff_line_no,
                        old=row.source_line_no,
                        new=row.target_line_no,
                        kind="added" if row.is_added else "removed" if row.is_removed else "context",
                        text=row.value.removesuffix("\n"),
                    )
                )
            hunks.append(rows)
        extension = patch.path.rsplit(".", 1)[-1].lower()
        files.append(File(path=patch.path, language=EXTENSIONS.get(extension, "other"), hunks=hunks))

    # unidiff accepts trailing patch metadata. Reject orphan additions and malformed hunks.
    for index, text in enumerate(code.split("\n"), 1):
        if index not in positions and (
            (text.startswith("+") and not text.startswith("+++ "))
            or (text.startswith("@@") and index + 1 not in positions)
        ):
            raise InvalidChange("The hunk lengths do not match the patch. Paste a complete git diff.")
    if not any(row.reviewable for f in files for h in f.hunks for row in h):
        raise InvalidChange("This diff has no added code. Include a text change with added lines.")
    return files
