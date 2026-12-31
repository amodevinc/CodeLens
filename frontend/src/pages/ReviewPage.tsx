import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import {
  ArrowUpRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  Files,
  GitPullRequest,
  FolderGit2,
  ListFilter,
  PencilLine,
  ScanLine,
  Sparkles,
  Wrench,
} from "lucide-react";
import type { compareReviews } from "../lib/compare";
import { api } from "../lib/api";
import type { Issue, ReviewDetail, Severity } from "../lib/types";
import { useAuth } from "../context/useAuth";
import { SourceView, Syntax } from "../components/SourceView";
import { Submit } from "./Submit";

function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("Copied");
    } catch {
      setState("Copy failed");
    }
    setTimeout(() => setState(""), 1800);
  }
  return (
    <button className="button copy" onClick={copy} aria-live="polite">
      {state === "Copied" ? <Check /> : <Copy />}
      {state || label}
    </button>
  );
}

function report(review: ReviewDetail) {
  return [
    review.summary,
    ...review.issues.map(
      (i) =>
        "**" +
        i.severity +
        "** · " +
        (i.path ?? review.language) +
        (i.line ? ":" + i.line : "") +
        " — " +
        (i.title ?? i.category) +
        "\n" +
        i.message +
        (i.suggestion ? "\n" + i.suggestion : ""),
    ),
  ].join("\n\n");
}

export function ReviewPage() {
  const { id } = useParams();
  const [review, setReview] = useState<ReviewDetail>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setReview(undefined);
    setFailed(false);
    api
      .get<ReviewDetail>("/reviews/" + (id ?? "example"), { signal: controller.signal })
      .then(({ data }) => {
        if (!controller.signal.aborted) setReview(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [id, attempt]);

  if (failed)
    return (
      <div className="status" role="alert">
        <p>
          {id
            ? "Could not open this review. Check that you are signed in to the right account."
            : "Could not load the example. Check that the CodeLens API is running."}
        </p>
        <button className="button" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </div>
    );
  if (!review || String(review.id ?? "") !== (id ?? "")) return <p className="status">Loading review…</p>;
  return <Workspace review={review} />;
}

function Workspace({ review }: { review: ReviewDetail }) {
  const { user } = useAuth();
  const comparison: ReturnType<typeof compareReviews> | undefined = useLocation().state?.comparison;
  const [draft, setDraft] = useState<string>();
  const [filter, setFilter] = useState<Severity | "all">("all");
  const [active, setActive] = useState<Issue | undefined>(review.issues[0]);
  const filtered = review.issues.filter((i) => filter === "all" || i.severity === filter);
  const rows = review.files.flatMap((file) => file.hunks.flat());
  const diff = review.language === "diff";

  function select(issue: Issue, fromCode = false) {
    setActive(issue);
    if (fromCode) setFilter("all");
    const pos = issue.position ?? issue.line;
    const line = document.getElementById("line-" + pos);
    const section = line?.closest("section");
    if (section && section.querySelector(".source")?.hasAttribute("hidden")) {
      section.querySelector("button")?.click();
    }
    requestAnimationFrame(() => {
      const target = fromCode ? document.getElementById("current-finding") : line;
      target?.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
  }

  function apply(issue: Issue) {
    const row = rows.find((row) => row.position === issue.position);
    if (!row || !issue.replacement || !["added", "source"].includes(row.kind)) return;
    const code = review.code.split("\n");
    const prefix = row.kind === "added" ? "+" : "";
    if (code[row.position - 1] !== prefix + row.text) return;
    code[row.position - 1] = prefix + issue.replacement;
    setDraft(code.join("\n"));
    window.scrollTo(0, 0);
  }

  if (draft !== undefined)
    return <Submit original={review} initialCode={draft} onCancel={() => setDraft(undefined)} />;
  const title = !review.id
    ? "Order validation"
    : diff
      ? "Review #" + review.id
      : (review.files[0]?.path ?? "Review");
  return (
    <main className="frame review">
      <div className="intro">
        <div>
          <div className="title-line">
            <h1>{title}</h1>
            <span className="tag">
              <GitPullRequest />
              {diff ? "Unified diff" : review.language}
            </span>
          </div>
          <div className="details">
            <span>
              <Files />
              {review.files.length} {review.files.length === 1 ? "file" : "files"}
            </span>
            {diff && (
              <span className="deltas">
                <b>+{rows.filter((r) => r.kind === "added").length}</b>
                <b>−{rows.filter((r) => r.kind === "removed").length}</b>
              </span>
            )}
            <span>
              {review.source === "openai" ? (
                <>
                  <Sparkles />
                  AI + local checks
                </>
              ) : (
                <>
                  <ScanLine />
                  Local checks
                </>
              )}
            </span>
            <span>
              Score <strong>{review.score}/100</strong>
            </span>
          </div>
        </div>
        <div className="actions">
          <CopyButton text={report(review)} label="Copy report" />
          {user ? (
            <button className="button primary" onClick={() => setDraft(review.code)}>
              <PencilLine />
              Edit &amp; rerun
            </button>
          ) : (
            <Link to="/register" className="button primary">
              Review your code
              <ArrowUpRight />
            </Link>
          )}
        </div>
      </div>
      {comparison && (
        <p className="notice" role="status">
          Previous review had {comparison.previous} {comparison.previous === 1 ? "finding" : "findings"}.{" "}
          <strong>{comparison.gone} no longer flagged</strong> · {comparison.recurring} repeated ·{" "}
          {comparison.added.length} new.
          {comparison.changedEngine && " Different checks ran this time."}
        </p>
      )}
      {/unavailable|checks cover|could not run|Showing the first/.test(review.summary) && (
        <p className="notice">{review.summary}</p>
      )}
      {review.context && (
        <details className="panel coverage" open>
          <summary>
            <FolderGit2 />
            Repository context{" "}
            <span>
              {review.context.indexed} {review.context.indexed === 1 ? "file" : "files"} indexed ·{" "}
              {review.context.expanded} changed {review.context.expanded === 1 ? "file" : "files"}{" "}
              reconstructed
            </span>
          </summary>
          <ul>
            {review.context.references.map((ref) => (
              <li key={ref.path}>
                <span>{ref.reason}</span>
                <code>
                  {ref.path}:{ref.line}
                </code>
              </li>
            ))}
            {!review.context.references.length && (
              <li>No related locations found. Check that the selected root matches the patch paths.</li>
            )}
          </ul>
        </details>
      )}
      <div className="workbench">
        <div className="file-stack">
          {review.files.map((file, i) => (
            <SourceView
              file={file}
              issues={review.issues}
              current={active}
              key={i}
              select={(issue) => select(issue, true)}
            />
          ))}
        </div>
        <aside className="panel findings">
          <div className="finding-head">
            <h2>
              Findings <span>{review.issues.length}</span>
            </h2>
            <label className="filter">
              <ListFilter />
              <select
                aria-label="Filter severity"
                value={filter}
                onChange={(e) => {
                  const value = e.target.value as typeof filter;
                  setFilter(value);
                  const first = review.issues.find((i) => value === "all" || i.severity === value);
                  if (first) select(first);
                  else setActive(undefined);
                }}
              >
                <option value="all">All levels</option>
                {(["high", "medium", "low"] as const).map((level) => (
                  <option value={level} key={level}>
                    {level[0].toUpperCase() + level.slice(1)} (
                    {review.issues.filter((i) => i.severity === level).length})
                  </option>
                ))}
              </select>
            </label>
          </div>
          {filtered.length === 0 && (
            <div className="empty">
              {review.issues.length === 0 ? (
                <>
                  <CheckCircle2 />
                  No findings from the checks run.
                </>
              ) : (
                "No findings at this level."
              )}
            </div>
          )}
          {filtered.map((issue, i) => {
            const open = active === issue;
            const line = rows.find((row) => row.position === issue.position);
            return (
              <article
                key={i}
                className={"finding " + issue.severity + (open ? " active" : "")}
                id={open ? "current-finding" : undefined}
              >
                <button
                  className="finding-toggle"
                  aria-expanded={open}
                  onClick={() => (open ? setActive(undefined) : select(issue))}
                >
                  <span className="location">
                    <span className="level">
                      <i />
                      {issue.severity}
                    </span>
                    <span className="reference">
                      {issue.path ?? review.language}
                      {issue.line && ":" + issue.line}
                    </span>
                    {comparison?.added.includes(review.issues.indexOf(issue)) && (
                      <span className="new">New</span>
                    )}
                    {open ? <ChevronDown /> : <ChevronRight />}
                  </span>
                  <strong>{issue.title || issue.category}</strong>
                </button>
                {open && (
                  <div className="finding-body">
                    <p>{issue.message}</p>
                    {issue.suggestion && (
                      <>
                        <h3>
                          <Wrench />
                          Suggested fix
                        </h3>
                        <p>{issue.suggestion}</p>
                      </>
                    )}
                    {issue.replacement && line && (
                      <>
                        <div className="patch">
                          <div>
                            <span>−</span>
                            <code>
                              <Syntax text={line.text.trimStart()} />
                            </code>
                          </div>
                          <div>
                            <span>+</span>
                            <code>
                              <Syntax text={issue.replacement.trimStart()} />
                            </code>
                          </div>
                        </div>
                        <div className="fix-actions">
                          <CopyButton label="Copy fix" text={issue.replacement} />
                          {user && (
                            <button className="button primary" onClick={() => apply(issue)}>
                              Apply to draft
                            </button>
                          )}
                        </div>
                      </>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </aside>
      </div>
    </main>
  );
}
