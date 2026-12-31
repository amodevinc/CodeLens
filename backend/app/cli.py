"""Review a unified diff or snippet from standard input without an account or DB."""

import argparse
import json
import os
import sys
from pathlib import Path

from app.ai_review import PENALTY, review_code
from app.changes import MAX_SIZE, SNIPPETS, InvalidChange
from app.repository import git_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=["diff", *SNIPPETS], default="diff")
    parser.add_argument(
        "--ai", action="store_true", help="Also send input to the configured OpenAI model"
    )
    parser.add_argument("--repo", type=Path, help="Read tracked source from this Git repository")
    parser.add_argument("--base", default="HEAD", help="Revision matching the old side of the diff")
    parser.add_argument("--json", action="store_true", help="Print machine-readable findings")
    parser.add_argument(
        "--fail-on", choices=PENALTY, help="Exit 1 for findings at or above this severity"
    )
    args = parser.parse_args()
    if args.ai and not os.getenv("OPENAI_API_KEY"):
        parser.error("--ai requires OPENAI_API_KEY")
    try:
        snapshot = git_snapshot(args.repo, args.base) if args.repo else None
        result = review_code(sys.stdin.read(MAX_SIZE + 1), args.language, args.ai, repository=snapshot)
    except InvalidChange as exc:
        parser.error(str(exc))
    if args.json:
        print(
            json.dumps(
                {
                    "summary": result.summary,
                    "score": result.score,
                    "source": result.source,
                    "context": result.context.model_dump() if result.context else None,
                    "issues": [i.model_dump() for i in result.issues],
                }
            )
        )
    else:
        print(result.summary)
        if result.context:
            print(
                f"Indexed {result.context.indexed} file{'s' if result.context.indexed != 1 else ''} at {result.context.revision[:12]}."
            )
            for ref in result.context.references:
                print(f"  {ref.reason} · {ref.path}:{ref.line}")
        for i in result.issues:
            print(f"{i.path}:{i.line} [{i.severity}] {i.title}\n  {i.message}\n  {i.suggestion}")
    if args.fail_on and any(PENALTY[i.severity] >= PENALTY[args.fail_on] for i in result.issues):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
