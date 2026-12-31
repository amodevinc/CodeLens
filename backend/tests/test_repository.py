import subprocess

import pytest

from app import ai_review, models
from app.ai_review import review_code
from app.changes import InvalidChange
from app.database import SessionLocal
from app.repository import MAX_FILE, Snapshot, git_snapshot

CONTRACT = """--- a/pkg/math.py
+++ b/pkg/math.py
@@ -1,2 +1,2 @@
-def multiply(a, b):
+def multiply(a, b, c):
     return a * b
"""
CALL = """--- a/pkg/run.py
+++ b/pkg/run.py
@@ -3 +3 @@
-value = times(4, 5)
+value = times(4)
"""
SOURCES = {
    "pkg/math.py": "def multiply(a, b):\n    return a * b\n",
    "pkg/run.py": "from .math import multiply as times\n\nvalue = times(4, 5)\n",
    "tests/test_math.py": "from pkg.math import multiply\nassert multiply(1, 2) == 2\n",
}


def test_git_snapshot_reads_tracked_regular_blobs_only(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    git("init", "-q")
    for path in [*SOURCES, ".hidden.py", "config/secret.py", "node_modules/example.ts", "binary.ts"]:
        target = tmp_path / path
        target.parent.mkdir(exist_ok=True)
        target.write_text(SOURCES.get(path, "\x00" if path == "binary.ts" else "excluded"))
    (tmp_path / "symlink.py").symlink_to(tmp_path / "pkg/run.py")
    git("add", ".")
    git(
        "-c",
        "user.email=example@example.org",
        "-c",
        "user.name=Test",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "sample",
    )
    (tmp_path / "pkg/math.py").write_text("dirty")
    (tmp_path / "private.py").write_text("untracked")
    snapshot = git_snapshot(tmp_path)
    assert snapshot.revision == git("rev-parse", "HEAD")
    assert snapshot.sources == SOURCES and snapshot.omitted == 1
    with pytest.raises(InvalidChange):
        git_snapshot(tmp_path, "--help")


@pytest.mark.parametrize(
    "path",
    [
        "../evil.py",
        "/tmp/out.ts",
        "a/.env.py",
        "key.pem",
        "x\\y.js",
        "app/credentials.ts",
        "build/assets.ts",
        "pkg/secret.js",
        "x.py\n",
    ],
)
def test_repository_path_policy(path):
    with pytest.raises(InvalidChange):
        Snapshot.uploaded({path: "pass"})


def test_repository_size_policy():
    with pytest.raises(InvalidChange):
        Snapshot.uploaded({"big.py": "x" * (MAX_FILE + 1)})


def test_new_call_points_to_definition_outside_diff():
    assert not review_code(CALL, "diff").issues
    result = review_code(CALL, "diff", repository=Snapshot.uploaded(SOURCES))
    (issue,) = result.issues
    assert (issue.rule, issue.path, issue.line) == ("python-call-arity", "pkg/run.py", 3)
    assert "pkg/math.py:1" in issue.message and result.context.expanded == 1
    assert result.context.references[0].reason == "Definition"


def test_changed_signature_marks_only_changed_lines_and_finds_tests():
    result = review_code(CONTRACT, "diff", repository=Snapshot.uploaded(SOURCES))
    (issue,) = result.issues
    assert issue.path == "pkg/math.py" and issue.line == 1
    assert {r.path for r in result.context.references} >= {"pkg/run.py", "tests/test_math.py"}
    assert result.context.indexed == 3
    fixed = CALL.replace("+value = times(4)", "+value = times(4, 5, 6)")
    test = "--- a/tests/test_math.py\n+++ b/tests/test_math.py\n@@ -2 +2 @@\n-assert multiply(1, 2) == 2\n+assert multiply(1, 2, 1) == 2\n"
    assert not review_code(CONTRACT + fixed + test, "diff", repository=Snapshot.uploaded(SOURCES)).issues


def test_stale_context_and_ambiguous_calls_do_not_create_findings():
    stale = {**SOURCES, "pkg/run.py": "value = 1\n"}
    result = review_code(CALL, "diff", repository=Snapshot.uploaded(stale))
    assert result.context.expanded == 0 and not result.issues
    for call in ["times(*args)", "times(1, b=2)", "times(1, 2)"]:
        assert not review_code(
            CALL.replace("times(4)", call), "diff", repository=Snapshot.uploaded(SOURCES)
        ).issues


def test_context_is_read_only_evidence_for_ai(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    sources = {
        **SOURCES,
        "pkg/math.py": SOURCES["pkg/math.py"] + "api_key = 'do-not-forward'\n",
        "another.py": "never_send_this = 7",
    }

    def fake(files, local, excerpts):
        assert "do-not-forward" not in str(excerpts) and "never_send_this" not in str(excerpts)
        assert "def multiply" in str(excerpts)
        return ai_review.Analysis(findings=[])

    monkeypatch.setattr(ai_review, "_openai_review", fake)
    assert review_code(CALL, "diff", repository=Snapshot.uploaded(sources)).source == "openai"


def test_api_stores_references_only_and_requires_explicit_ai(client, auth_headers, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setattr(ai_review, "_openai_review", lambda *_: pytest.fail("unexpected AI request"))
    response = client.post(
        "/reviews",
        headers=auth_headers,
        json={"language": "diff", "code": CALL, "repository_files": SOURCES},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["context"]["indexed"] == 3
    assert "return a * b" not in response.text
    with SessionLocal() as db:
        stored = db.get(models.ReviewContext, data["id"])
        assert "return a * b" not in stored.coverage_json
    assert client.get(f"/reviews/{data['id']}", headers=auth_headers).json() == data
    assert (
        client.post(
            "/reviews",
            headers=auth_headers,
            json={"language": "diff", "code": CALL, "repository_files": {"../lib.py": "pass"}},
        ).status_code
        == 422
    )


def test_link_typescript_export_and_javascript_test():
    files = {
        "src/helpers.ts": "export function roundOrder(amount: number) {return amount;}",
        "tests/cart.test.js": "expect(orderTotal()).toBe(4);",
    }
    patch = "--- /dev/null\n+++ b/src/cart.ts\n@@ -0,0 +1,3 @@\n+export function orderTotal() {\n+  return roundOrder(4);\n+}\n"
    result = review_code(patch, "diff", repository=Snapshot.uploaded(files))
    assert [(r.reason, r.path) for r in result.context.references][:2] == [
        ("Definition", "src/helpers.ts"),
        ("Test", "tests/cart.test.js"),
    ]
