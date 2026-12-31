"""Review a unified diff or snippet from standard input without an account or DB."""

import argparse
import json
import os
import sys

from app.ai_review import PENALTY, review_code
from app.changes import MAX_SIZE, SNIPPETS, InvalidChange


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=["diff", *SNIPPETS], default="diff")
    parser.add_argument(
        "--ai", action="store_true", help="Also send input to the configured OpenAI model"
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable findings")
    parser.add_argument(
        "--fail-on", choices=PENALTY, help="Exit 1 for findings at or above this severity"
    )
    args = parser.parse_args()
    if args.ai and not os.getenv("OPENAI_API_KEY"):
        parser.error("--ai requires OPENAI_API_KEY")
    try:
        result = review_code(sys.stdin.read(MAX_SIZE + 1), args.language, args.ai)
    except InvalidChange as exc:
        parser.error(str(exc))
    if args.json:
        print(
            json.dumps(
                {
                    "summary": result.summary,
                    "score": result.score,
                    "source": result.source,
                    "issues": [i.model_dump() for i in result.issues],
                }
            )
        )
    else:
        print(result.summary)
        for i in result.issues:
            print(f"{i.path}:{i.line} [{i.severity}] {i.title}\n  {i.message}\n  {i.suggestion}")
    if args.fail_on and any(PENALTY[i.severity] >= PENALTY[args.fail_on] for i in result.issues):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
