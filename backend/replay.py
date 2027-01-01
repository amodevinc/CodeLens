"""Exercise the installed reviewer with simulated provider responses and no network."""

import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

import httpx
from openai import OpenAI

from app.ai_review import review_code

ORIGINAL = "try:\n    seats = int(raw)\nexcept:\n    seats = 0"
REVISED = ORIGINAL.replace("except:", "except ValueError:")
CLEAN = '{"findings":[]}'
FINDING = json.dumps(
    {
        "findings": [
            {
                "position": 4,
                "evidence": "seats = 0",
                "severity": "medium",
                "category": "correctness",
                "title": "Invalid input looks like a zero-seat request",
                "message": "A typo in the seat count silently becomes a request for zero seats.",
                "suggestion": "Return a validation error so the caller can correct the number.",
                "replacement": None,
            }
        ]
    }
)
CASES = [
    ("empty", "Empty object", ORIGINAL, "{}"),
    ("malformed", "Broken JSON", ORIGINAL, "{"),
    ("timeout", "Timeout", ORIGINAL, None),
    ("finding", "Valid finding", REVISED, FINDING),
    ("clean", "Clean review", REVISED, CLEAN),
    ("miss", "Missed bug", ORIGINAL, CLEAN),
]
PAGE = Path(__file__).resolve().parents[1] / "frontend/public/replay.html"


def provider(reply, status="completed"):
    """Keep the SDK's real structured-output parser in the loop."""

    def respond(request):
        if reply is None:
            raise httpx.ReadTimeout("simulated timeout", request=request)
        return httpx.Response(
            200,
            json={
                "id": "resp_replay",
                "object": "response",
                "status": status,
                "created_at": 1,
                "model": "offline",
                "output": [
                    {
                        "id": "msg_replay",
                        "type": "message",
                        "role": "assistant",
                        "status": status,
                        "content": [
                            {"type": "output_text", "annotations": [], "text": reply}
                        ],
                    }
                ],
            },
        )

    def client(**options):
        return OpenAI(
            base_url="https://replay.invalid/v1/",
            http_client=httpx.Client(
                transport=httpx.MockTransport(respond), trust_env=False
            ),
            **options,
        )

    return patch("app.ai_review.OpenAI", side_effect=client)


def run_cases():
    rows = []
    for case, label, code, reply in CASES:
        with (
            patch.dict(os.environ, OPENAI_API_KEY="offline"),
            provider(reply) as request,
        ):
            result = review_code(code, "python")
            request.assert_called_once()
        rows.append(
            {
                "id": case,
                "label": label,
                "code": code,
                "reply": reply,
                "summary": result.summary,
                "issues": [i.model_dump() for i in result.issues],
                "score": result.score,
                "source": result.source,
                "fallback_reason": result.fallback_reason,
            }
        )
    return rows


def update_page(rows):
    start = '<script type="application/json" id="cases">'
    head, tail = PAGE.read_text(encoding="utf-8").split(start, 1)
    _, rest = tail.split("</script>", 1)
    data = json.dumps(rows, indent=2).replace("<", r"\u003c")
    PAGE.write_text(f"{head}{start}\n{data}\n</script>{rest}", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update", action="store_true", help="refresh the browser replay"
    )
    parser.add_argument("--json", action="store_true", help="print complete results")
    args = parser.parse_args()
    rows = run_cases()
    if args.update:
        update_page(rows)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        print("Simulated replies / local review engine\n")
        print(f"{'Case':<16} {'Checks':<12} {'Reason':<17} {'Score':>5}   Lines")
        for row in rows:
            lines = ", ".join(str(i["line"]) for i in row["issues"])
            checks = "AI + local" if row["source"] == "openai" else "local"
            print(
                f"{row['label']:<16} {checks:<12} "
                f"{row['fallback_reason'] or '-':<17} {row['score']:>5g}   {lines or '-'}"
            )
