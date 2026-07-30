"""
Code review engine.

Uses the OpenAI API when OPENAI_API_KEY is set. Otherwise falls back to a
deterministic, rule-based static analyzer so the demo works with zero
external dependencies or secrets -- useful for local dev, CI, and anyone
cloning the repo without an API key.
"""
import json
import os
import re
from dataclasses import dataclass, field


@dataclass
class ReviewResult:
    summary: str
    issues: list[dict]
    score: float
    source: str = "rule_based"


# ---------------------------------------------------------------------------
# Rule-based fallback reviewer
# ---------------------------------------------------------------------------

RULES = [
    {
        "pattern": re.compile(r"except\s*:\s*$", re.MULTILINE),
        "category": "error-handling",
        "severity": "high",
        "message": "Bare 'except:' swallows all exceptions, including KeyboardInterrupt/SystemExit. Catch a specific exception type.",
    },
    {
        "pattern": re.compile(r"\bprint\s*\("),
        "category": "logging",
        "severity": "low",
        "message": "print() found -- consider structured logging for production code paths.",
    },
    {
        "pattern": re.compile(r"#\s*(TODO|FIXME|XXX)", re.IGNORECASE),
        "category": "maintenance",
        "severity": "low",
        "message": "Unresolved TODO/FIXME comment.",
    },
    {
        "pattern": re.compile(r"\beval\s*\(|\bexec\s*\("),
        "category": "security",
        "severity": "high",
        "message": "eval()/exec() on dynamic input is a code-injection risk.",
    },
    {
        "pattern": re.compile(r"(password|secret|api_key|token)\s*=\s*[\"'][^\"']+[\"']", re.IGNORECASE),
        "category": "security",
        "severity": "high",
        "message": "Possible hardcoded credential/secret.",
    },
    {
        "pattern": re.compile(r"^\s*except\s+Exception\s*:\s*$", re.MULTILINE),
        "category": "error-handling",
        "severity": "medium",
        "message": "Catching bare Exception is broad -- prefer specific exception types where possible.",
    },
]


def _rule_based_review(code: str) -> ReviewResult:
    issues: list[dict] = []

    for rule in RULES:
        for match in rule["pattern"].finditer(code):
            line = code[: match.start()].count("\n") + 1
            issues.append(
                {
                    "category": rule["category"],
                    "severity": rule["severity"],
                    "line": line,
                    "message": rule["message"],
                }
            )

    for i, line in enumerate(code.splitlines(), start=1):
        if len(line) > 120:
            issues.append(
                {
                    "category": "style",
                    "severity": "low",
                    "line": i,
                    "message": f"Line exceeds 120 characters ({len(line)}).",
                }
            )

    severity_penalty = {"low": 2, "medium": 6, "high": 12}
    score = max(0.0, 100.0 - sum(severity_penalty.get(i["severity"], 4) for i in issues))

    if not issues:
        summary = "No issues found by the static checks. Clean pass."
    else:
        by_cat: dict[str, int] = {}
        for issue in issues:
            by_cat[issue["category"]] = by_cat.get(issue["category"], 0) + 1
        parts = ", ".join(f"{count} {cat}" for cat, count in sorted(by_cat.items()))
        summary = f"Found {len(issues)} issue(s): {parts}."

    return ReviewResult(summary=summary, issues=issues, score=round(score, 1), source="rule_based")


# ---------------------------------------------------------------------------
# OpenAI-backed reviewer (used automatically when OPENAI_API_KEY is set)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a precise, senior code reviewer. Given a code snippet, return a JSON object with:
- "summary": one or two sentence overview
- "issues": array of {"category": string, "severity": "low"|"medium"|"high", "line": int or null, "message": string}
- "score": number 0-100, where 100 is flawless

Be specific and only flag real issues (bugs, security, error handling, missing edge cases, style problems that matter).
Respond with JSON only, no prose outside the JSON object."""


def _openai_review(code: str, language: str) -> ReviewResult | None:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None

    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Language: {language}\n\nCode:\n{code}"},
            ],
            response_format={"type": "json_object"},
            temperature=0,
        )
        content = response.choices[0].message.content
        data = json.loads(content)
        return ReviewResult(
            summary=data.get("summary", ""),
            issues=data.get("issues", []),
            score=float(data.get("score", 0)),
            source="openai",
        )
    except Exception:
        # Any API/network/parsing failure -> fall back rather than 500 the request.
        return None


def review_code(code: str, language: str = "python") -> ReviewResult:
    result = _openai_review(code, language)
    if result is not None:
        return result
    return _rule_based_review(code)
