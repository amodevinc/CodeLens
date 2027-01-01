import json
from unittest.mock import patch

import pytest

from app.ai_review import review_code
from replay import CLEAN, FINDING, ORIGINAL, PAGE, provider, run_cases


@pytest.mark.parametrize(
    "reply,reason",
    [
        ("{", "invalid_json"),
        (None, "provider_error"),
        *[
            (json.dumps(value), "invalid_review")
            for value in [
                {},
                [],
                None,
                {"summary": "OK"},
                {"findings": {}},
                {"findings": None},
                {"findings": [None]},
                {"findings": [], "score": 100},
                *[
                    {"findings": [dict(json.loads(FINDING)["findings"][0], **change)]}
                    for change in [
                        {"position": True},
                        {"position": "4"},
                        {"severity": "critical"},
                        {"category": 42},
                        {"replacement": []},
                        {"title": None},
                    ]
                ],
            ]
        ],
    ],
)
def test_invalid_reply_preserves_local_finding(monkeypatch, reply, reason):
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    with provider(reply):
        result = review_code(ORIGINAL)
    assert (result.source, result.fallback_reason) == ("rule_based", reason)
    assert [(i.line, i.severity, i.rule) for i in result.issues] == [
        (3, "high", "E722")
    ]
    assert result.score == 88


def test_incomplete_reply(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    with provider(CLEAN, status="incomplete"):
        result = review_code(ORIGINAL)
    assert result.fallback_reason == "incomplete"
    assert result.score == 88


def test_bad_reply_never_pollutes_history(client, auth_headers, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    with provider("{}"):
        created = client.post(
            "/reviews", json={"code": ORIGINAL, "use_ai": True}, headers=auth_headers
        )
    assert created.status_code == 201
    body = created.json()
    assert body.pop("fallback_reason") == "invalid_review"
    assert body["source"] == "rule_based" and body["issues"][0]["line"] == 3
    assert client.get(f"/reviews/{body['id']}", headers=auth_headers).json() == body
    stats = client.get("/reviews/stats", headers=auth_headers).json()
    assert stats["average_score"] == 88 and stats["issues_by_severity"] == {"high": 1}


def test_no_key_and_local_only_are_distinct():
    with patch("app.ai_review.OpenAI") as sdk:
        assert review_code(ORIGINAL).fallback_reason == "no_key"
        assert review_code(ORIGINAL, use_ai=False).fallback_reason is None
        sdk.assert_not_called()


def test_replay_matches_engine_and_expected_routes():
    rows = run_cases()
    assert [
        (
            r["id"],
            r["fallback_reason"],
            r["source"],
            r["score"],
            [(i["line"], i["rule"]) for i in r["issues"]],
        )
        for r in rows
    ] == [
        ("empty", "invalid_review", "rule_based", 88, [(3, "E722")]),
        ("malformed", "invalid_json", "rule_based", 88, [(3, "E722")]),
        ("timeout", "provider_error", "rule_based", 88, [(3, "E722")]),
        ("finding", None, "openai", 94, [(4, "openai")]),
        ("clean", None, "openai", 100, []),
        ("miss", None, "openai", 88, [(3, "E722")]),
    ]
    assert (
        rows[-1]["reply"] == rows[-2]["reply"] and rows[-1]["code"] != rows[-2]["code"]
    )
    saved = PAGE.read_text().split('<script type="application/json" id="cases">')[1]
    assert json.loads(saved.split("</script>")[0]) == rows, (
        "Run python replay.py --update"
    )


def test_fallback_only_for_requested_ai(client, auth_headers):
    for options, expected in [({}, None), ({"use_ai": False}, None), ({"use_ai": True}, "no_key")]:
        body = client.post("/reviews", json={"code": ORIGINAL, **options}, headers=auth_headers).json()
        assert body["source"] == "rule_based"
        if expected is None:
            assert "fallback_reason" not in body
        else:
            assert body["fallback_reason"] == expected
