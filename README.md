# CodeLens

CodeLens reviews Git diffs and code snippets. **Local checks run on every review.** An optional LLM can add findings, but a clean model reply can’t erase a bug the local reviewer caught.

<a href="https://amodevinc.github.io/amodevinc/codelens/">
  <picture>
    <source media="(max-width: 640px)" srcset="https://raw.githubusercontent.com/amodevinc/CodeLens/main/docs/review-mobile.svg">
    <img src="docs/review.svg" width="100%" alt="CodeLens rejects an empty simulated model response. Static checks catch a bare except on line 3 of snippet.py and score the snippet 88 out of 100.">
  </picture>
</a>

**[Replay six cases](https://amodevinc.github.io/amodevinc/codelens/)** · [Run the app](#run-locally) · [Review a pull request](#automatic-github-reviews) · [Inspect the tests](backend/tests/test_model_reviews.py)

## The bug that passed as a review

I gave the [original reviewer](https://github.com/amodevinc/CodeLens/blob/4ccb28dac3b31666f92af3602d2a4eec3d18b03c/backend/app/ai_review.py#L137-L156) a simulated reply of `{}`. Its parser filled in the missing fields. A blank review appeared to have zero findings.

```diff
- Original   0 findings    blank model review
+ Current    1 finding     line 3 · bare except
```

That line can swallow an operator’s attempt to interrupt the program. Catching `ValueError` handles invalid text while letting an interrupt through. The [current reviewer](backend/app/ai_review.py) runs local checks first, validates the model response and checks each proposed finding against the actual source line.

## Replay the review

[Open the replay in your browser](https://amodevinc.github.io/amodevinc/codelens/). Compare **Clean review** with **Missed bug**. The simulated reply is identical. The local check changes the score.

[Offline HTML](frontend/public/replay.html) · The same example also works without a connection.

| Simulated reply | What CodeLens kept | Score |
| --- | --- | ---: |
| Empty object · `{}` | Local finding on line 3 | 88 |
| Broken JSON · `{` | Local finding on line 3 | 88 |
| Timeout | Local finding on line 3 | 88 |
| Valid finding on corrected code | Model flags the zero-seat default on line 4 | 94 |
| Clean review on corrected code | No findings | 100 |
| Same clean review on original code | **Local rule E722 still catches line 3** | 88 |

<details>
<summary><strong>Why does the same model reply produce two scores?</strong></summary>

The model returned `{"findings":[]}` both times. Only the handler changed.

```diff
- except ValueError:
+ except:
```

The second version triggers a high-severity local finding. CodeLens deducts 12 points, even though the model found nothing. It calculates the score itself. These six cases test review behavior. They do not measure model accuracy.

</details>

After [installing the backend](#run-locally), run the [replay](backend/replay.py) from the project root. A mock HTTP transport supplies responses to the installed SDK. The real parser, source checks and scoring logic run locally. The tests compare every saved browser result with a fresh run.

```sh
backend/.venv/bin/python backend/replay.py
```

## Review a change

Try the two-file example without an account or an API key. CodeLens traces definitions, references and tests across Python, JavaScript and TypeScript, links each finding to the affected line and suggests a change. To reproduce the replay’s first finding in the editor, sign in, choose **New review → Load example** and run local checks. Change `except:` to `except ValueError:` and rerun to see the score rise from 88 to 100.

## Run locally

Use Python 3.11 and Node 24. From the project root, start the API in one terminal.

```sh
cd backend
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Start the web app in another terminal.

```sh
cd frontend
npm ci
npm run dev
```

Open [CodeLens](http://localhost:5173) or the [API docs](http://localhost:8000/docs). The web app defaults to http://localhost:8000. Set `VITE_API_URL` in `frontend/.env` to use another API.

1. Select a finding in the example to jump to the line. Select a gutter marker to return to the explanation.
2. Register to save reviews. Paste the output of `git diff`, open a patch file, or switch the input format to a snippet.
3. Choose **Apply to draft** for a proposed one-line replacement, or **Edit & rerun** for manual changes. Inspect edits before submitting. Changes stay in the draft until you run the review. CodeLens never writes to the repository being reviewed.
4. Compare the result with the prior run. The comparison matches findings by path, rule, category, title and trimmed source line, counting duplicate occurrences separately. An edited line can stop matching even if the underlying problem remains. The comparison appears immediately after a rerun. Each saved version remains available in **History**.

## Review from your terminal

Use the virtual environment above. Run these from the backend directory. The CLI reads standard input and needs no web server, database or account.

```sh
.venv/bin/python -m app.cli < app/example.diff
git diff --cached | .venv/bin/python -m app.cli --repo .. --fail-on high
.venv/bin/python -m app.cli --language python --json < app/main.py
```

To run against another repository, keep the working directory here and use `git -C /path/to/repo diff`. Exit status 0 means analysis completed below the requested threshold, 1 means a finding met the threshold, and 2 means invalid input or failed analysis. Inspect the summary for coverage warnings, especially with mixed languages. The CLI does not save a review.

## Repository context

Use **Attach folder** with a unified diff and select the repository root. Review the included paths before pressing **Run review**. The browser sends eligible source text to the API with the patch. Browser snapshots can include untracked files. Hidden directories, common dependency and build folders, sensitive filenames, and unsupported formats are excluded. The API accepts a `repository_files` map of relative paths to UTF-8 source strings. It never opens a client-supplied filesystem path. History retains the submitted patch, findings, counts and related line references. The extra files are discarded after analysis. Reattach the folder when reviewing another draft.

The CLI reads regular tracked blobs from the revision matching the old side of the patch. It defaults to HEAD, skips symlinks, and does not read uncommitted context. For another repository, run these commands from the CodeLens backend.

```sh
repo=/path/to/your/project
base=$(git -C "$repo" merge-base main HEAD)
git -C "$repo" diff "$base" HEAD | .venv/bin/python -m app.cli --repo "$repo" --base "$base" --json
```

The index covers up to 2,000 eligible files, 128 KiB each and 8 MiB total. CodeLens reconstructs changed files in memory when the hunk text and offsets match. A mismatch falls back to the supplied hunks. Independent of AI, the Python analyzer checks simple positional calls across directly imported functions, including callers whose function signatures changed elsewhere. It skips dynamic and ambiguous cases such as decorated functions and unpacked arguments. Related locations across the three languages are ranked by identifier matches. The optional model receives up to 12 selected excerpts of at most 1,200 characters each. Only added lines can receive findings.

## Automatic GitHub reviews

The [review workflow](.github/workflows/codelens.yml) runs after CI completes on opened, reopened, updated and ready-for-review pull requests. It also runs when tests fail. Drafts are skipped. No hosted CodeLens backend, account or API key is required. This workflow reviews PRs in the repository containing CodeLens.

- The job uses the trusted default checkout and installs its pinned dependencies. It reads PR file patches through GitHub's API, uses the base commit for context and never checks out or runs the proposed branch. The [workflow_run trigger](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run) consumes no artifacts or caches from the PR. No changes to GitHub’s default public-repository event policy are required.
- Permissions are limited to reading contents and writing pull requests. The workflow submits a single advisory COMMENT review per head commit. It cannot approve, request changes or merge through the review code. Up to eight high or medium findings appear inline. If GitHub rejects line placement, CodeLens retries with locations in the review body.
- The reviewer rechecks both commit IDs before posting. Runs are serialized and stale revisions are skipped. Already reviewed commits are skipped. Files missing complete patches, pure deletions and files outside the review limits are counted as skipped. A review with no eligible input assigns no score.
- By default GitHub runs deterministic checks only. For optional same-repository AI review, set the Actions variable `CODELENS_AI` to `true` and supply the `OPENAI_API_KEY` Actions secret. Forks stay local. Enabling AI sends source data to a third party and can incur API charges. Disable **CodeLens PR review** in Actions to stop automatic reviews.

## Analysis and limits

- The server parses unified diffs with unidiff. Only nonblank additions are eligible for findings. Context and deletions inform analysis. Binary changes, pure deletions and renames without new text have no eligible lines. Inputs are limited to 100,000 characters, 5,000 lines, 30 files and 80 hunks. Split larger patches.
- Local analysis uses isolated Ruff checks and tokenization for Python, and tree-sitter parsing with targeted JavaScript and TypeScript rules. It can spot mutable defaults, broad exception handlers, invalid NaN comparisons and asynchronous callbacks passed to forEach. Partial hunks can lack context. The analyzer never executes submitted code or reads paths in a patch.
- Optional AI review sees the supplied files and hunks together. It uses the OpenAI Responses API with Structured Outputs. A finding must cite an eligible input row and reproduce its text. The server supplies the file and target line, removes duplicate model findings at a location within a category and rejects multiline replacements. Matching the source verifies location only. Review suggestions manually and run your own tests.
- The score starts at 100 and subtracts 12, 6 or 2 per high, medium or low finding, with a floor of zero. Results are capped at 100 findings. A high score cannot establish correctness. Unsupported files in mixed diffs get a coverage notice. An entirely unsupported change needs AI review or a supported input.
- Repository references are limited to the selected snapshot. The review job does not run tests on submitted code. Check CI and inspect suggestions before accepting a fix.

## Configuration and privacy

The default database is `backend/codelens.db`. Saved reviews include submitted text. Remove secrets and sensitive data before submitting. The list endpoint omits full code and replacement lines. The API adds a separate review_contexts table when it starts. Only the submitting account can reopen a saved review. Existing rows use the original schema.

For optional settings, copy `backend/.env.example` to `backend/.env` and run `uvicorn app.main:app --env-file .env` from the backend directory. Use a stable random `SECRET_KEY` for persistent sessions and across workers. When it is blank the API generates a process-local key and previous tokens expire on restart.

The web form defaults to local checks. With `OPENAI_API_KEY` configured, selecting **Include OpenAI review** sends the change and local finding locations to OpenAI. The CLI requires `--ai` and an exported key. For requests with attached files, `use_ai` must be explicitly true to send context to the model. Without a snapshot, omitting `use_ai` retains the original automatic behavior. Send `"use_ai": false` for local analysis only. The default model is `gpt-5.4-mini`, configurable through `OPENAI_MODEL`. Requests set `store=False`. Model errors leave local findings visible with a warning. No key is needed for tests.

When a model call fails, the submission response includes a `fallback_reason` and the saved summary explains what happened. Explicitly asking for AI without a configured key returns `no_key`. Intentional local reviews omit the reason. To use a different browser origin during local development, set `FRONTEND_ORIGIN` on the API server.

## API

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | Public | API availability and AI configuration |
| GET | `/reviews/example` | Public | Fixed, unsaved local example |
| POST | `/auth/register`, `/auth/login` | Public | Create an account or obtain a bearer token |
| GET | `/auth/me` | Signed in | Current user |
| POST | `/reviews` | Signed in | Review and save `code`, `language` and optional `use_ai` preference for this request |
| GET | `/reviews` | Signed in | History, newest first |
| GET | `/reviews/{id}` | Owner | Reopen a saved review with source and line mapping |
| GET | `/reviews/stats` | Signed in | Counts and score timeline |

## Verify

Run `make verify` from the project root after setup. It runs Ruff, pytest, frontend lint, the frontend comparison and folder filtering tests and a production build. The SDK tests use a mock HTTP transport. GitHub Actions runs these checks on pushes and pull requests targeting main or master.

After changing review behavior, inspect `backend/.venv/bin/python backend/replay.py --json`. Refresh the offline example with `backend/.venv/bin/python backend/replay.py --update` and run the checks again.

## Design references

[GitHub Copilot code review](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/code-review) uses project context and suggests fixes. [Claude Code Review](https://code.claude.com/docs/en/code-review) verifies findings and posts severity-ranked comments. [Cursor’s June 2026 Bugbot update](https://cursor.com/blog/bugbot-updates-june-2026) describes pre-push and incremental reviews. CodeLens brings the review and correction workflow to supplied patches, with a local option for each supported language.
