import { useState } from "react";
import { ChevronDown, ChevronRight, FileCode2, MessageSquare } from "lucide-react";
import type { Issue, ReviewFile } from "../lib/types";

// Render source as React text nodes, even when it contains HTML.
const tokens =
  /("[^"\n]*"|'[^'\n]*'|\x60[^\x60\n]*\x60|\/\/.*|#.*|\b(?:async|await|const|let|var|function|export|import|from|def|class|if|else|elif|try|catch|except|return|throw|new|for|in|of|while|raise|pass|true|false|null|undefined|True|False|None|NaN)\b|\b\d+\b|\b\w+(?=\())/g;

export function Syntax({ text }: { text: string }) {
  return text.split(tokens).map((part, i) => {
    if (!(i % 2)) return part;
    const style = /^['"\x60]/.test(part)
      ? "str"
      : /^[#/]/.test(part)
        ? "comment"
        : /^(?:\d|NaN|None|true|false|null)/.test(part)
          ? "num"
          : /^(?:[a-z]+[A-Z_]|[A-Z]|print|len)/.test(part)
            ? "fn"
            : "kw";
    return (
      <span className={style} key={i}>
        {part}
      </span>
    );
  });
}

export function SourceView({
  file,
  issues,
  current,
  select,
}: {
  file: ReviewFile;
  issues: Issue[];
  current?: Issue;
  select: (issue: Issue) => void;
}) {
  const [closed, setClosed] = useState(false);
  const lines = file.hunks.flat();
  const diff = lines.some((row) => row.kind !== "source");
  const markers = new Map<number, Issue[]>();
  for (const issue of issues) {
    const pos = issue.position ?? (!diff ? issue.line : null);
    if (pos != null) markers.set(pos, [...(markers.get(pos) ?? []), issue]);
  }
  return (
    <section className="panel file">
      <button className="file-head" aria-expanded={!closed} onClick={() => setClosed(!closed)}>
        {closed ? <ChevronRight /> : <ChevronDown />}
        <FileCode2 />
        <span className="path">{file.path}</span>
        {diff && (
          <span className="deltas ml-auto">
            <b>+{lines.filter((r) => r.kind === "added").length}</b>
            <b>−{lines.filter((r) => r.kind === "removed").length}</b>
          </span>
        )}
      </button>
      <div className="source" hidden={closed} tabIndex={0} role="region" aria-label={file.path + " source"}>
        {file.hunks.map((hunk, i) => (
          <div className="hunk" key={i}>
            {i > 0 && <div className="separator">⋯</div>}
            {hunk.map((row) => {
              const flagged = markers.get(row.position);
              const selected = current && flagged?.includes(current);
              const mark = selected ? current : flagged?.[0];
              return (
                <div
                  key={row.position}
                  id={"line-" + row.position}
                  className={["line", row.kind, selected ? "selected" : "", mark?.severity].join(" ")}
                >
                  <span className="annotation">
                    {mark && (
                      <button aria-label={"Show finding on line " + row.new} onClick={() => select(mark)}>
                        <MessageSquare size={14} />
                      </button>
                    )}
                  </span>
                  {diff && <span className="ln">{row.old}</span>}
                  <span className="ln">{row.new}</span>
                  <span className="sign">
                    {row.kind === "added" ? "+" : row.kind === "removed" ? "−" : " "}
                  </span>
                  <code>
                    <Syntax text={row.text} />
                  </code>
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </section>
  );
}
