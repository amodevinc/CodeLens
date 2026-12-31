# CodeLens

Review a Git diff before pushing, or check a Python, JavaScript or TypeScript snippet. CodeLens links each finding to the affected line, explains the risk and suggests a change. Try the two-file example without an account or an API key.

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
git diff --cached | .venv/bin/python -m app.cli --fail-on high
.venv/bin/python -m app.cli --language python --json < app/main.py
```

To run against another repository, keep the working directory here and use `git -C /path/to/repo diff`. Exit status 0 means analysis completed below the requested threshold, 1 means a finding met the threshold, and 2 means invalid input or failed analysis. Inspect the summary for coverage warnings, especially with mixed languages. The CLI does not save a review.

## Analysis and limits

- The server parses unified diffs with unidiff. Only nonblank additions are eligible for findings. Context and deletions inform analysis. Binary changes, pure deletions and renames without new text have no eligible lines. Inputs are limited to 100,000 characters, 5,000 lines, 30 files and 80 hunks. Split larger patches.
- Local analysis uses isolated Ruff checks and tokenization for Python, and tree-sitter parsing with targeted JavaScript and TypeScript rules. It can spot mutable defaults, broad exception handlers, invalid NaN comparisons and asynchronous callbacks passed to forEach. Partial hunks can lack context. The analyzer never executes submitted code or reads paths in a patch.
- Optional AI review sees the supplied files and hunks together. It uses the OpenAI Responses API with Structured Outputs. A finding must cite an eligible input row and reproduce its text. The server supplies the file and target line, removes duplicate model findings at a location within a category and rejects multiline replacements. Matching the source verifies location only. Review suggestions manually and run your own tests.
- The score starts at 100 and subtracts 12, 6 or 2 per high, medium or low finding, with a floor of zero. Results are capped at 100 findings. A high score cannot establish correctness. Unsupported files in mixed diffs get a coverage notice. An entirely unsupported change needs AI review or a supported input.
- CodeLens has no access to unseen repository files, CI results or live pull requests. It does not publish comments, apply changes to disk or run tests on submitted code.

## Configuration and privacy

The default database is `backend/codelens.db`. Saved reviews include submitted text. Remove secrets and sensitive data before submitting. The list endpoint omits full code and replacement lines. Only the submitting account can reopen a saved review. Existing rows use the original schema.

For optional settings, copy `backend/.env.example` to `backend/.env` and run `uvicorn app.main:app --env-file .env` from the backend directory. Use a stable random `SECRET_KEY` for persistent sessions and across workers. When it is blank the API generates a process-local key and previous tokens expire on restart.

The web form defaults to local checks. With `OPENAI_API_KEY` configured, selecting **Include OpenAI review** sends the change and local finding locations to OpenAI. The CLI requires `--ai` and an exported key. The API retains its original automatic behavior when the request omits `use_ai`. Send `"use_ai": false` for local analysis only. The default model is `gpt-5.4-mini`, configurable through `OPENAI_MODEL`. Requests set `store=False`. Model errors leave local findings visible with a warning. No key is needed for tests.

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

Run `make verify` from the project root after setup. It runs Ruff, pytest, frontend lint, the rerun comparison tests and a production build. The SDK tests use a mock HTTP transport. GitHub Actions runs these checks on pushes and pull requests targeting main or master.

## Design references

[GitHub Copilot code review](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/code-review) uses project context and suggests fixes. [Claude Code Review](https://code.claude.com/docs/en/code-review) verifies findings and posts severity-ranked comments. [Cursor’s June 2026 Bugbot update](https://cursor.com/blog/bugbot-updates-june-2026) describes pre-push and incremental reviews. CodeLens brings the review and correction workflow to supplied patches, with a local option for each supported language.
