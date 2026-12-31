import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
} from "recharts";
import { api } from "../lib/api";
import type { Review, ReviewStats } from "../lib/types";
import { scoreColor } from "../lib/format";

export function Dashboard() {
  const [stats, setStats] = useState<ReviewStats | null>(null);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function load() {
      const [statsRes, reviewsRes] = await Promise.all([
        api.get<ReviewStats>("/reviews/stats"),
        api.get<Review[]>("/reviews"),
      ]);
      setStats(statsRes.data);
      setReviews(reviewsRes.data);
      setLoading(false);
    }
    load().catch(() => setError(true));
  }, []);

  if (error)
    return (
      <div className="status" role="alert">
        <p>Could not load your review history.</p>
        <button className="button" onClick={() => window.location.reload()}>
          Try again
        </button>
      </div>
    );

  if (loading) {
    return <div className="p-10 text-center text-slate-500">Loading...</div>;
  }

  const categoryData = Object.entries(stats?.issues_by_category ?? {}).map(([name, count]) => ({
    name,
    count,
  }));
  const timelineData = stats?.reviews_over_time ?? [];

  return (
    <div className="frame py-10">
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-semibold text-slate-900">Review history</h1>
        <Link to="/submit" className="button primary">
          New review
        </Link>
      </div>

      <div className="mb-8 grid grid-cols-2 gap-4 md:grid-cols-4">
        <StatCard label="Total Reviews" value={stats?.total_reviews ?? 0} />
        <StatCard
          label="Average Score"
          value={stats?.average_score ?? 0}
          colorClass={scoreColor(stats?.average_score ?? 0)}
        />
        <StatCard label="High Severity" value={stats?.issues_by_severity?.high ?? 0} />
        <StatCard label="Categories Flagged" value={Object.keys(stats?.issues_by_category ?? {}).length} />
      </div>

      {reviews.length === 0 ? (
        <div className="rounded-md border border-dashed border-slate-300 p-10 text-center text-sm text-slate-500">
          No reviews yet.{" "}
          <Link to="/submit" className="underline">
            Run your first review
          </Link>
          .
        </div>
      ) : (
        <>
          <div className="mb-8 grid gap-6 md:grid-cols-2">
            <div className="panel p-4">
              <h2 className="mb-3 text-sm font-medium text-slate-700">Issues by category</h2>
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={categoryData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#3454e8" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="panel p-4">
              <h2 className="mb-3 text-sm font-medium text-slate-700">Score over time</h2>
              <ResponsiveContainer width="100%" height={220}>
                <LineChart data={timelineData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 12 }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Line
                    type="monotone"
                    dataKey="score"
                    stroke="#3454e8"
                    strokeWidth={2}
                    dot={timelineData.length < 24}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="panel">
            <h2 className="border-b border-slate-200 px-4 py-3 text-sm font-medium text-slate-700">
              Saved reviews
            </h2>
            <div className="divide-y divide-slate-100">
              {reviews.map((r) => (
                <Link
                  to={"/reviews/" + r.id}
                  key={r.id}
                  className="flex items-center justify-between gap-4 px-4 py-3 text-sm hover:bg-slate-50"
                >
                  <div>
                    <p className="text-slate-700">
                      <strong>#{r.id}</strong> · {r.issues[0]?.path || r.language} · {r.summary}
                    </p>
                    <p className="text-xs text-slate-500">
                      {r.language} ·{" "}
                      {new Date(
                        r.created_at.endsWith("Z") || r.created_at.includes("+")
                          ? r.created_at
                          : r.created_at + "Z",
                      ).toLocaleString()}{" "}
                      · {r.source === "openai" ? "AI + local checks" : "Local checks"}
                    </p>
                  </div>
                  <span className={`text-lg font-semibold ${scoreColor(r.score)}`}>{r.score}</span>
                </Link>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function StatCard({ label, value, colorClass }: { label: string; value: number; colorClass?: string }) {
  return (
    <div className="panel p-4">
      <p className="text-xs text-slate-500">{label}</p>
      <p className={`text-2xl font-semibold ${colorClass ?? "text-slate-900"}`}>{value}</p>
    </div>
  );
}
