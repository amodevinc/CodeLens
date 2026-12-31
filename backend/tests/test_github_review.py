import json
from pathlib import Path

import httpx
import pytest

from app import github_review
from app.github_review import review_pull
from app.repository import Snapshot

HEAD = "a" * 40
BASE = "b" * 40
PR = {
    "state": "open",
    "head": {"sha": HEAD, "repo": {"id": 2}},
    "base": {"sha": BASE, "repo": {"id": 1}},
}
FILE = {
    "filename": "src/use.py",
    "additions": 2,
    "patch": "@@ -0,0 +1,2 @@\n+from src.util import normalize\n+value = normalize(1, True)",
}


class GitHub:
    """Simulate API boundaries only. Analyze real patches through the review engine."""

    def __init__(self):
        self.pr = PR
        self.files = [FILE]
        self.reviews = []
        self.posts = []
        self.inline_status = 201
        self.new_head = False

    def request(self, request):
        path = request.url.path
        if request.method == "POST":
            assert path == "/pulls/12/reviews"
            body = json.loads(request.content)
            self.posts.append(body)
            return httpx.Response(self.inline_status if body.get("comments") else 201, json={})
        if path == "/pulls/12":
            return httpx.Response(200, json=self.pr)
        if path == "/pulls/12/files":
            if self.new_head:
                self.pr = {**PR, "head": {**PR["head"], "sha": "c" * 40}}
            return httpx.Response(200, json=self.files)
        assert path == "/pulls/12/reviews"
        offset = (int(request.url.params["page"]) - 1) * 100
        return httpx.Response(200, json=self.reviews[offset : offset + 100])

    def run(self, *, publish=True, use_ai=False):
        with httpx.Client(
            base_url="https://github.invalid/", transport=httpx.MockTransport(self.request)
        ) as client:
            return review_pull(
                client, {"number": 12, "pull_request": PR}, Path("."), use_ai=use_ai, publish=publish
            )


@pytest.fixture()
def github(monkeypatch):
    def snapshot(_, ref):
        assert ref == BASE
        return Snapshot({"src/util.py": "def normalize(text):\n    return text"}, revision=BASE)

    monkeypatch.setattr(github_review, "git_snapshot", snapshot)
    return GitHub()


def test_posts_single_advisory_review_with_target_coordinates(github):
    github.run()
    (review,) = github.posts
    assert review["commit_id"] == HEAD and review["event"] == "COMMENT"
    assert "1 source file indexed" in review["body"]
    (comment,) = review["comments"]
    assert comment["path"] == "src/use.py" and comment["line"] == 2 and comment["side"] == "RIGHT"
    assert "src/util.py:1" in comment["body"]


def test_fork_cannot_use_model(github, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    monkeypatch.setattr("app.ai_review._openai_review", lambda *_: pytest.fail("fork called AI"))
    github.run(use_ai=True)
    assert github.posts


def test_no_duplicate_and_ignore_spoofed_marker(github):
    item = {"commit_id": HEAD, "body": f"<!-- codelens:v1:{HEAD} -->", "user": {"login": "contributor"}}
    github.reviews = [item] * 100
    github.run()
    assert len(github.posts) == 1
    github.reviews.append({**item, "user": {"login": "github-actions[bot]"}})
    assert "Already reviewed" in github.run()
    assert len(github.posts) == 1


def test_draft_closed_and_stale_are_skipped(github):
    for details in [{"draft": True}, {"state": "closed"}, {"base": {"sha": "f" * 40}}]:
        github.pr = {**PR, **details}
        github.run()
    github.pr = PR
    github.new_head = True
    github.run()
    assert not github.posts


def test_dry_run_and_fallback_when_github_rejects_location(github):
    github.run(publish=False)
    assert not github.posts
    github.inline_status = 422
    github.run()
    assert len(github.posts) == 2
    assert "comments" not in github.posts[-1]
    assert "src/use.py" in github.posts[-1]["body"]


def test_unsupported_or_truncated_changes_are_reported_without_score(github):
    github.files = [
        {**FILE, "additions": 5},
        {**FILE, "filename": "config/passwords.py"},
        {"filename": "article.md", "additions": 1},
        {**FILE, "patch": None},
    ]
    github.run()
    body = github.posts[0]["body"]
    assert "Skipped 4 files" in body and "No score" in body


def test_limits_noise_and_disables_mentions(github):
    github.files = [
        {
            **FILE,
            "filename": "pkg/@team.py",
            "additions": 10,
            "patch": "@@ -0,0 +1,10 @@\n" + "\n".join(["+eval(data)"] * 10),
        }
    ]
    github.run()
    assert len(github.posts[0]["comments"]) == 8
    assert "@team" not in github.posts[0]["body"]


def test_permission_failure_is_not_retried(github):
    github.inline_status = 403
    with pytest.raises(httpx.HTTPStatusError):
        github.run()
    assert len(github.posts) == 1


def run_event():
    return {
        "repository": {"id": 1},
        "workflow_run": {
            "event": "pull_request",
            "path": ".github/workflows/ci.yml",
            "head_sha": HEAD,
            "head_repository": {"id": 2},
            "pull_requests": [{**PR, "number": 12}],
            "conclusion": "failure",
        },
    }


def test_completed_ci_resolves_fork_without_artifacts(github):
    event = run_event()
    event["workflow_run"]["pull_requests"] = []

    def transport(request):
        if request.url.path == f"/commits/{HEAD}/pulls":
            return httpx.Response(200, json=[{**PR, "number": 12}])
        return github.request(request)

    with httpx.Client(
        base_url="https://github.invalid/", transport=httpx.MockTransport(transport)
    ) as client:
        result = github_review.review_run(client, event, Path("."))
    assert "Submitted" in result and len(github.posts) == 1


@pytest.mark.parametrize(
    "override",
    [
        {"event": "push"},
        {"path": "other.yml"},
        {"conclusion": "cancelled"},
        {"head_sha": "c" * 40},
        {"head_repository": {"id": 42}},
    ],
)
def test_different_origin_or_revision_never_posts(github, override):
    event = run_event()
    event["workflow_run"].update(override)
    with httpx.Client(
        base_url="https://github.invalid/", transport=httpx.MockTransport(github.request)
    ) as client:
        github_review.review_run(client, event, Path("."))
    assert not github.posts


def test_same_repository_review_run_posts_once(github):
    event = run_event()
    event["workflow_run"]["head_repository"] = {"id": 1}
    github.pr = {**PR, "head": {"sha": HEAD, "repo": {"id": 1}}}
    with httpx.Client(
        base_url="https://github.invalid/", transport=httpx.MockTransport(github.request)
    ) as client:
        result = github_review.review_run(client, event, Path("."))
    assert "Submitted" in result
    assert github.posts[0]["commit_id"] == HEAD
