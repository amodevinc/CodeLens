import json
from pathlib import Path

import httpx
import pytest
from openai import OpenAI

from app import ai_review
from app.ai_review import review_code
from app.changes import InvalidChange

EXAMPLE = Path(__file__).parents[1].joinpath("app/example.diff").read_text()
PATCH = """--- a/pkg/run.py
+++ b/pkg/run.py
@@ -47,2 +47,2 @@
 print("existing")
-eval(raw)
+print("new")
@@ -92 +92,2 @@
 run()
+exec(task)
--- /dev/null
+++ b/new.ts
@@ -0,0 +1,2 @@
+const amount = parseFloat(input);
+if (amount === NaN) return;
"""


def test_added_lines_only_with_precise_new_file_locations():
    result = review_code(PATCH.replace("\n", "\r\n"), "diff")
    assert [(i.path, i.line, i.position) for i in result.issues] == [
        ("pkg/run.py", 93, 9),
        ("new.ts", 2, 14),
        ("pkg/run.py", 48, 6),
    ]
    assert result.issues[1].replacement == "if (Number.isNaN(amount)) return;"
    assert result.score == 74


@pytest.mark.parametrize(
    "bad",
    [
        " ",
        "not a diff",
        "+++ b/no-source\n@@ -1 +1 @@\n-a\n+b",
        PATCH + "+extra",
        PATCH.replace("+1,2", "+1,3"),
        "--- a/x\n+++ /dev/null\n@@ -1 +0,0 @@\n-hello",
        "x\x00",
    ],
)
def test_invalid_or_unreviewable_input(bad):
    with pytest.raises(InvalidChange):
        review_code(bad, "diff")


def test_snippets_and_changed_code_are_parsed_as_data():
    assert not review_code('# print(1)\ntext = "eval(x)"').issues
    assert not review_code('// debugger;\nconst a = "eval(x)"', "javascript").issues
    assert [
        i.rule for i in review_code('api_key = "abc"\ndef collect(items=[]):\n    return items').issues
    ] == ["literal-secret", "B006"]
    code = "items.forEach(async (x: Item) => await save(x));"
    assert review_code(code, "typescript").issues[0].rule == "async-for-each"
    assert (
        review_code("const é = π !== NaN;", "typescript").issues[0].replacement
        == "const é = !Number.isNaN(π);"
    )
    assert not review_code("items.forEach(save);", "javascript").issues
    with pytest.raises(InvalidChange, match="Local checks cover"):
        review_code("test", "unknown")


def test_example_is_public_unsaved_and_editable(client, auth_headers, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setattr(ai_review, "_openai_review", lambda *_: pytest.fail("local only"))
    demo = client.get("/reviews/example").json()
    assert demo["code"] == EXAMPLE
    assert "id" not in demo and len(demo["issues"]) == 3
    assert client.get("/reviews", headers=auth_headers).json() == []
    issue = demo["issues"][0]
    lines = EXAMPLE.split("\n")
    lines[issue["position"] - 1] = "+" + issue["replacement"]
    fixed = client.post(
        "/reviews",
        json={"code": "\n".join(lines), "language": "diff", "use_ai": False},
        headers=auth_headers,
    ).json()
    assert len(fixed["issues"]) == 2
    assert fixed["score"] > demo["score"]


def test_review_detail_belongs_to_user(client, auth_headers):
    res = client.post("/reviews", json={"code": PATCH, "language": "diff"}, headers=auth_headers)
    assert res.status_code == 201
    url = f"/reviews/{res.json()['id']}"
    assert client.get(url, headers=auth_headers).json() == res.json()
    assert client.get(url).status_code == 401
    client.post("/auth/register", json={"email": "other@example.com", "password": "password123"})
    token = client.post(
        "/auth/login", data={"username": "other@example.com", "password": "password123"}
    ).json()
    assert (
        client.get(url, headers={"Authorization": "Bearer " + token["access_token"]}).status_code == 404
    )
    item = client.get("/reviews", headers=auth_headers).json()[0]
    assert "code" not in item and "files" not in item
    assert not any(i["replacement"] for i in item["issues"])
    assert (
        client.post("/reviews", json={"code": " ", "language": "diff"}, headers=auth_headers).status_code
        == 422
    )


def test_ai_sdk_validates_anchors_and_keeps_local_results(monkeypatch):
    candidate = {
        "position": 6,
        "evidence": 'print("new")',
        "category": "reliability",
        "severity": "medium",
        "title": "Example",
        "message": "Example scenario",
        "suggestion": "Example fix",
        "replacement": "a\nb",
    }
    findings = [
        candidate,
        candidate,
        dict(candidate, position=4, evidence='print("existing")'),
        dict(candidate, position=5, evidence="eval(raw)"),
        dict(candidate, position=1000),
        dict(candidate, position=13, evidence="made up"),
    ]

    def transport(request):
        body = json.loads(request.content)
        assert body["store"] is False and body["text"]["format"]["strict"] is True
        return httpx.Response(
            200,
            json={
                "id": "resp_test",
                "object": "response",
                "created_at": 1,
                "status": "completed",
                "model": body["model"],
                "output": [
                    {
                        "id": "msg_test",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "annotations": [],
                                "text": json.dumps({"findings": findings}),
                            }
                        ],
                    }
                ],
            },
        )

    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setattr(
        ai_review,
        "OpenAI",
        lambda **kw: OpenAI(http_client=httpx.Client(transport=httpx.MockTransport(transport)), **kw),
    )
    result = review_code(PATCH, "diff")
    assert result.source == "openai"
    assert len(result.issues) == 4
    (issue,) = [i for i in result.issues if i.rule == "openai"]
    assert (issue.path, issue.line, issue.replacement) == ("pkg/run.py", 48, None)


def test_model_error_is_visible(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setattr(
        ai_review,
        "OpenAI",
        lambda **kw: OpenAI(
            http_client=httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))), **kw
        ),
    )
    result = review_code("eval(user_input)")
    assert "unavailable" in result.summary
    assert result.source == "rule_based" and result.issues[0].rule == "S307"


def test_local_engine_failure_does_not_score_a_clean_pass(monkeypatch):
    monkeypatch.setattr("app.checks.RUFF", "/nonexistent/ruff")
    with pytest.raises(InvalidChange, match="Local analysis failed"):
        review_code("print(123)")


def test_limits_and_mixed_language_coverage():
    for change in ("x" * 100_001, "y\n" * 5000 + "y", PATCH.replace("-47,2", "-0,2")):
        with pytest.raises(InvalidChange):
            review_code(change, "diff")
    assert "Local checks cover" in review_code(PATCH.replace("new.ts", "new.rs"), "diff").summary


def test_cli_quality_gate_and_data(monkeypatch, capsys):
    import io

    from app.cli import main

    monkeypatch.setattr("sys.stdin", io.StringIO(EXAMPLE))
    monkeypatch.setattr("sys.argv", ["codelens", "--fail-on", "high", "--json"])
    assert main() == 1
    result = json.loads(capsys.readouterr().out)
    assert result["issues"][0]["line"] == 15
    assert "code" not in result
    monkeypatch.setattr("sys.stdin", io.StringIO("print('abc')"))
    monkeypatch.setattr("sys.argv", ["codelens", "--language", "python", "--fail-on", "high"])
    assert main() == 0
