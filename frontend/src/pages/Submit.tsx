import { useState, type FormEvent } from "react";
import { api } from "../lib/api";
import type { Review } from "../lib/types";
import { severityColor, scoreColor } from "../lib/format";

const SAMPLE_CODE = `def process(items):
    try:
        for item in items:
            print(item)
            result = eval(item.expr)
    except:
        pass
    return result
`;

export function Submit() {
  const [code, setCode] = useState(SAMPLE_CODE);
  const [language, setLanguage] = useState("python");
  const [result, setResult] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    setResult(null);
    try {
      const { data } = await api.post<Review>("/reviews", { code, language });
      setResult(data);
    } catch {
      setError("Review failed. Is the backend running?");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl px-6 py-10">
      <h1 className="mb-1 text-2xl font-semibold text-slate-900">New Review</h1>
      <p className="mb-6 text-sm text-slate-500">
        Paste code below. Uses the OpenAI reviewer if <code className="rounded bg-slate-100 px-1">OPENAI_API_KEY</code> is
        set on the backend, otherwise falls back to the built-in static analyzer.
      </p>

      <form onSubmit={handleSubmit} className="grid gap-6 md:grid-cols-2">
        <div>
          <div className="mb-2 flex items-center justify-between">
            <label className="text-sm font-medium text-slate-700">Code</label>
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="rounded-md border border-slate-300 px-2 py-1 text-sm"
            >
              <option value="python">Python</option>
              <option value="javascript">JavaScript</option>
              <option value="typescript">TypeScript</option>
            </select>
          </div>
          <textarea
            value={code}
            onChange={(e) => setCode(e.target.value)}
            rows={16}
            spellCheck={false}
            className="w-full rounded-md border border-slate-300 bg-slate-900 p-4 font-mono text-sm text-slate-100 focus:border-slate-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={submitting}
            className="mt-3 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {submitting ? "Reviewing..." : "Run Review"}
          </button>
          {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
        </div>

        <div>
          <label className="mb-2 block text-sm font-medium text-slate-700">Result</label>
          {!result && (
            <div className="flex h-64 items-center justify-center rounded-md border border-dashed border-slate-300 text-sm text-slate-400">
              Submit code to see the review
            </div>
          )}
          {result && (
            <div className="rounded-md border border-slate-200 bg-white p-4">
              <div className="mb-3 flex items-center justify-between">
                <span className={`text-3xl font-bold ${scoreColor(result.score)}`}>{result.score}</span>
                <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-1 text-xs text-slate-500">
                  {result.source === "openai" ? "LLM review" : "Static analysis"}
                </span>
              </div>
              <p className="mb-4 text-sm text-slate-700">{result.summary}</p>
              <div className="space-y-2">
                {result.issues.length === 0 && (
                  <p className="text-sm text-emerald-600">No issues found.</p>
                )}
                {result.issues.map((issue, i) => (
                  <div key={i} className={`rounded-md border px-3 py-2 text-sm ${severityColor(issue.severity)}`}>
                    <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wide">
                      <span>{issue.category}</span>
                      <span>{issue.severity}{issue.line ? ` · line ${issue.line}` : ""}</span>
                    </div>
                    <p className="mt-1">{issue.message}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </form>
    </div>
  );
}
