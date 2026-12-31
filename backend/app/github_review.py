"""Advisory GitHub reviews. Only the trusted checkout supplies executable code."""

import json
import os
import re
import sys
from pathlib import Path

import httpx

from app.ai_review import ReviewResult, review_code
from app.changes import MAX_SIZE, InvalidChange, parse_change
from app.repository import allowed, git_snapshot

ACTIONS_BOT = "github-actions[bot]"
MAX_INLINE = 8
MAX_PAGES = 30
SHA = re.compile("[0-9a-f]{40}")


class ReviewError(Exception):
    """A safe diagnostic for the Actions log."""


def _page_items(client, endpoint):
    for page in range(1, MAX_PAGES + 1):
        response = client.get(endpoint, params={"per_page": 100, "page": page})
        response.raise_for_status()
        items = response.json()
        yield from items
        if len(items) < 100:
            return
    raise ReviewError("GitHub pagination limit reached. Split the pull request.")


def _patch(files):
    """Use the filenames and addition counts supplied by the GitHub Files API."""
    chunks, skipped = [], 0
    size, lines, hunks = 0, 0, 0
    for entry in files:
        path = entry["filename"]
        patch = entry.get("patch")
        if not (entry.get("additions") and allowed(path) and patch and patch.startswith("@@ ")):
            skipped += 1
            continue
        chunk = f"--- a/{path}\n+++ b/{path}\n{patch.rstrip(chr(10))}\n"
        count = chunk.count("\n")
        n_hunks = chunk.count("\n@@ ")
        if (
            size + len(chunk) > MAX_SIZE
            or len(chunks) >= 30
            or lines + count > 5000
            or hunks + n_hunks > 80
        ):
            skipped += 1
            continue
        try:
            parsed = parse_change(chunk, "diff")
        except InvalidChange:
            skipped += 1
            continue
        if (
            len(parsed) != 1
            or parsed[0].path != path
            or sum(r.kind == "added" for h in parsed[0].hunks for r in h) != entry["additions"]
        ):
            skipped += 1
            continue
        chunks.append(chunk)
        size += len(chunk)
        lines += count
        hunks += n_hunks
    return "".join(chunks), skipped


def _literal(text):
    # Keep untrusted prose inert inside a Markdown code span.
    return "`" + " ".join(text.split()).replace("`", "'").replace("@", "＠")[:500] + "`"


def _payload(result: ReviewResult | None, head: str, marker: str, skipped: int):
    body = ["### CodeLens review", marker]
    comments = []
    if result:
        context = result.context
        engine = "Local checks + OpenAI" if result.source == "openai" else "Local checks"
        body += [
            result.summary,
            (
                f"{engine} · {context.indexed} source file{'s' if context.indexed != 1 else ''} indexed · "
                f"{context.expanded} changed file{'s' if context.expanded != 1 else ''} reconstructed."
            ),
        ]
        related = [r for r in context.references if r.reason != "Surrounding code"]
        if related:
            body.append(
                "Related code\n"
                + "\n".join(f"- {r.reason} · {_literal(r.path)} (line {r.line})" for r in related[:5])
            )
        eligible = {
            (f.path, row.new, row.position)
            for f in result.files
            for h in f.hunks
            for row in h
            if row.kind == "added" and row.reviewable
        }
        for issue in result.issues:
            if (
                issue.severity == "low"
                or len(comments) >= MAX_INLINE
                or (issue.path, issue.line, issue.position) not in eligible
            ):
                continue
            text = (
                f"**{issue.severity.title()}** · {_literal(issue.title or issue.category)}\n\n"
                f"{_literal(issue.message)}\n\nSuggested fix\n\n{_literal(issue.suggestion or '')}"
            )
            comments.append({"path": issue.path, "line": issue.line, "side": "RIGHT", "body": text})
        if len(result.issues) > len(comments):
            body.append(
                f"{len(result.issues) - len(comments)} additional findings. "
                "Only the first eight high or medium findings appear inline."
            )
    else:
        body.append("No eligible source additions to review. No score was assigned.")
    if skipped:
        body.append(
            f"Skipped {skipped} file{'s' if skipped != 1 else ''} due to file type, missing additions, incomplete patches or review limits."
        )
    body.append(f"Advisory review of `{head[:12]}`.")
    return {"body": "\n\n".join(body), "event": "COMMENT", "commit_id": head, "comments": comments}


def review_pull(client, event, repo: Path, *, use_ai=False, publish=False):
    pr = event["pull_request"]
    number = int(event["number"])
    head, base = pr["head"]["sha"], pr["base"]["sha"]
    if not SHA.fullmatch(head) or not SHA.fullmatch(base) or number < 1:
        raise ReviewError("Invalid pull request coordinates.")
    endpoint = f"pulls/{number}"
    marker = f"<!-- codelens:v1:{head} -->"

    def current():
        details = client.get(endpoint).raise_for_status().json()
        return (
            details["state"] == "open"
            and not details.get("draft")
            and details["head"]["sha"] == head
            and details["base"]["sha"] == base
        )

    if pr.get("draft") or not current():
        return "Skipped draft, closed or superseded pull request."
    if any(
        r.get("user")
        and r["user"].get("login") == ACTIONS_BOT
        and r.get("commit_id") == head
        and marker in (r.get("body") or "")
        for r in _page_items(client, endpoint + "/reviews")
    ):
        return "Already reviewed this revision."

    patch, skipped = _patch(_page_items(client, endpoint + "/files"))
    result = None
    if patch:
        same_repo = (pr["head"].get("repo") or {}).get("id") == pr["base"]["repo"]["id"]
        result = review_code(
            patch, "diff", use_ai=use_ai and same_repo, repository=git_snapshot(repo, base)
        )
    payload = _payload(result, head, marker, skipped)
    if not publish:
        return f"Dry run complete. {len(payload['comments'])} inline comments prepared."
    if not current():
        return "Pull request changed during review. Skipped posting."
    response = client.post(endpoint + "/reviews", json=payload)
    if response.status_code == 422 and payload["comments"] and current():
        # GitHub sometimes cannot anchor comments in large or outdated diffs.
        notes = [
            f"{_literal(c['path'])} (line {c['line']})\n\n{c['body']}" for c in payload.pop("comments")
        ]
        payload["body"] += "\n\n" + "\n\n".join(notes)
        response = client.post(endpoint + "/reviews", json=payload)
    response.raise_for_status()
    return f"Submitted advisory review for {head[:12]}."


def review_run(client, event, repo: Path, *, use_ai=False):
    """Resolve the triggering revision using GitHub metadata, never PR artifacts."""
    run = event["workflow_run"]
    if (
        run["event"] != "pull_request"
        or run["path"] != ".github/workflows/ci.yml"
        or run.get("conclusion") == "cancelled"
    ):
        return "No eligible PR workflow."
    sha = run["head_sha"]
    if not SHA.fullmatch(sha):
        raise ReviewError("Invalid workflow revision.")
    base_id = event["repository"]["id"]
    head_id = (run.get("head_repository") or {}).get("id")
    if not head_id:
        return "Head repository is unavailable."
    # GitHub can omit pull_requests for forks. Only follow a matching open PR
    # against this repository with the exact revision that was checked.
    links = run.get("pull_requests") or _page_items(client, f"commits/{sha}/pulls")
    outcomes = []
    for link in links:
        if (
            link["base"]["repo"]["id"] != base_id
            or link["head"]["sha"] != sha
            or link.get("state", "open") != "open"
        ):
            continue
        number = int(link["number"])
        pr = client.get(f"pulls/{number}").raise_for_status().json()
        if (
            pr["base"]["repo"]["id"] != base_id
            or pr["head"]["sha"] != sha
            or (pr["head"].get("repo") or {}).get("id") != head_id
        ):
            continue
        outcomes.append(
            review_pull(
                client,
                {"number": number, "pull_request": pr},
                repo,
                use_ai=use_ai and head_id == base_id,
                publish=True,
            )
        )
    return " ".join(outcomes) or "No open PR matches this revision."


def main():
    try:
        if os.environ.get("GITHUB_EVENT_NAME") != "workflow_run":
            raise ReviewError("Expected a workflow_run event.")
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        full_name = os.environ["GITHUB_REPOSITORY"]
        if event["repository"]["full_name"] != full_name or not re.fullmatch(
            r"[\w.-]+/[\w.-]+", full_name
        ):
            raise ReviewError("Repository mismatch.")
        headers = {
            "Authorization": "Bearer " + os.environ.pop("GITHUB_TOKEN"),
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
        }
        with httpx.Client(
            base_url=f"https://api.github.com/repos/{full_name}/",
            headers=headers,
            timeout=30,
            follow_redirects=False,
        ) as client:
            print(
                review_run(
                    client,
                    event,
                    Path(os.environ["GITHUB_WORKSPACE"]),
                    use_ai=bool(os.getenv("OPENAI_API_KEY")),
                )
            )
    except httpx.HTTPStatusError as exc:
        sys.exit(
            f"GitHub returned HTTP {exc.response.status_code}. Check Actions permissions and PR state."
        )
    except (ReviewError, InvalidChange) as exc:
        sys.exit(str(exc))
    except (httpx.RequestError, KeyError, ValueError, OSError):
        sys.exit("Could not read the GitHub event, source snapshot or API response.")


if __name__ == "__main__":
    main()
