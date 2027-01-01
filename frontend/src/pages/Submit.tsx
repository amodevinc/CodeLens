import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, FileCode2, FolderGit2, Play, Upload, X } from "lucide-react";
import { isAxiosError } from "axios";
import { sourceFolder } from "../lib/repository";
import { compareReviews } from "../lib/compare";
import { api } from "../lib/api";
import type { ReviewDetail } from "../lib/types";

const formats = {
  diff: "Unified diff",
  python: "Python",
  javascript: "JavaScript",
  typescript: "TypeScript",
};
const limit = 100_000;

interface Draft {
  original?: ReviewDetail;
  initialCode?: string;
  onCancel?: () => void;
}

export function Submit({ original, initialCode, onCancel }: Draft) {
  const navigate = useNavigate();
  const [code, setCode] = useState(initialCode ?? "");
  const [language, setLanguage] = useState(original?.language ?? "diff");
  const [aiAvailable, setAvailable] = useState(false);
  const [useAI, setUseAI] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [folder, setFolder] = useState<Awaited<ReturnType<typeof sourceFolder>>>();
  const folderPicker = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api
      .get("/health")
      .then(({ data }) => setAvailable(data.ai_available))
      .catch(() => setAvailable(false));
  }, []);

  async function upload(file: File) {
    if (file.size > 4 * limit) {
      setError("The file is too large. Choose a smaller change.");
      return;
    }
    try {
      const text = await file.text();
      if (text.includes("\0")) throw Error();
      const extension = file.name.split(".").pop()?.toLowerCase();
      setLanguage(
        extension === "py"
          ? "python"
          : extension === "js"
            ? "javascript"
            : extension === "ts"
              ? "typescript"
              : "diff",
      );
      setCode(text.replace(/\r\n?/g, "\n"));
      setError("");
    } catch {
      setError("Choose a text patch or source file.");
    }
  }

  async function attach(files: File[]) {
    if (!files.length) return;
    setError("");
    setReading(true);
    setFolder(undefined);
    try {
      setFolder(await sourceFolder(files));
    } catch {
      setError("Choose a repository containing Python, JavaScript or TypeScript files.");
    } finally {
      setReading(false);
    }
  }

  async function run(event: FormEvent) {
    event.preventDefault();
    if (busy || reading || !code.trim() || code.length > limit) return;
    setError("");
    setBusy(true);
    try {
      const { data } = await api.post<ReviewDetail>("/reviews", {
        code,
        language,
        use_ai: useAI,
        repository_files: language === "diff" ? folder?.sources : undefined,
      });
      navigate("/reviews/" + data.id, {
        state: original ? { comparison: compareReviews(original, data) } : null,
      });
    } catch (e) {
      const detail = isAxiosError(e) && e.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "Review failed. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="frame composer">
      {onCancel && (
        <button className="plain back" onClick={onCancel} disabled={busy}>
          <ArrowLeft />
          Back to review
        </button>
      )}
      <h1>{original ? "Edit and review again" : "New review"}</h1>
      <p className="sub">
        {original
          ? "Your edits will be saved as a separate review."
          : "Paste a unified diff or a code snippet, or open a local file. Reviews are saved. Leave out private code and secrets."}
      </p>
      <form onSubmit={run}>
        <section className="panel">
          <div className="file-head">
            <FileCode2 />
            <select
              disabled={busy}
              value={language}
              aria-label="Input format"
              onChange={(e) => setLanguage(e.target.value)}
            >
              {Object.entries(formats).map(([id, text]) => (
                <option key={id} value={id}>
                  {text}
                </option>
              ))}
            </select>
            <input
              type="file"
              hidden
              ref={input}
              aria-label="Patch or source file"
              accept=".diff,.patch,.py,.ts,.js"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void upload(file);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              className="plain ml-auto"
              onClick={() => input.current?.click()}
              disabled={busy}
            >
              <Upload />
              Open file
            </button>
          </div>
          <textarea
            aria-label="Code to review"
            spellCheck={false}
            autoCapitalize="off"
            autoCorrect="off"
            rows={17}
            disabled={busy}
            value={code}
            onChange={(e) => {
              setCode(e.target.value);
              if (/^(diff --git |--- .+\n\+\+\+ )/.test(e.target.value)) setLanguage("diff");
            }}
            placeholder={language === "diff" ? "Paste the output of git diff here…" : "Paste your code here…"}
          />
          <div className="editor-foot">
            <button type="button" disabled={busy || !code} className="plain" onClick={() => setCode("")}>
              Clear
            </button>
            {!original && !code && (
              <button
                type="button"
                disabled={busy || reading}
                className="plain"
                onClick={() => {
                  setLanguage("python");
                  setCode("try:\n    seats = int(raw)\nexcept:\n    seats = 0");
                  setError("");
                  setFolder(undefined);
                }}
              >
                Load example
              </button>
            )}
            <span className={code.length > limit ? "danger" : ""}>
              {code.length.toLocaleString()} / 100,000
            </span>
          </div>
        </section>
        {language === "diff" && (
          <section className="attachment">
            <input
              type="file"
              hidden
              multiple
              aria-label="Repository folder"
              ref={(node) => {
                folderPicker.current = node;
                node?.setAttribute("webkitdirectory", "");
              }}
              onChange={(e) => {
                void attach(Array.from(e.target.files ?? []));
                e.target.value = "";
              }}
            />
            <div>
              <strong>
                <FolderGit2 />
                {folder ? folder.name : "Repository context"}
              </strong>
              {folder ? (
                <p>
                  {folder.count} source files selected · {folder.skipped} excluded. These files go to the
                  server for this review only.
                </p>
              ) : (
                <p>
                  {original?.context
                    ? "Reattach the folder to include repository context again."
                    : "Optional. Choose the project root to check related definitions, callers and tests."}
                </p>
              )}
              {folder && (
                <details>
                  <summary>Review selected files</summary>
                  <ul>
                    {Object.keys(folder.sources).map((path) => (
                      <li key={path}>{path}</li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
            {folder ? (
              <button type="button" className="button" disabled={busy} onClick={() => setFolder(undefined)}>
                <X />
                Remove
              </button>
            ) : (
              <button
                type="button"
                className="button"
                disabled={busy || reading}
                onClick={() => folderPicker.current?.click()}
              >
                {reading ? "Reading…" : "Attach folder"}
              </button>
            )}
          </section>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="submit-actions">
          <div>
            {aiAvailable && (
              <label>
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={useAI}
                  onChange={(e) => setUseAI(e.target.checked)}
                />{" "}
                Include OpenAI review
              </label>
            )}
            <p className="sub">
              {useAI
                ? "The change and relevant excerpts go to OpenAI. Your history stores the change and reference locations."
                : "Local checks only. Your history stores the change and reference locations."}{" "}
              Remove secrets first.
            </p>
          </div>
          <button
            className="button primary"
            disabled={busy || reading || !code.trim() || code.length > limit}
          >
            <Play />
            {busy ? "Reviewing…" : "Run review"}
          </button>
        </div>
      </form>
    </main>
  );
}
