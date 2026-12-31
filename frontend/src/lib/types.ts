export type Severity = "low" | "medium" | "high";

export interface Issue {
  category: string;
  severity: Severity;
  line: number | null;
  message: string;
  path: string | null;
  position: number | null;
  title: string | null;
  suggestion: string | null;
  replacement: string | null;
  rule: string | null;
}

export interface Review {
  id: number;
  language: string;
  summary: string;
  issues: Issue[];
  score: number;
  source: "openai" | "rule_based";
  created_at: string;
}

export interface SourceLine {
  position: number;
  new: number | null;
  old: number | null;
  kind: "added" | "removed" | "source" | "context";
  text: string;
}

export interface ReviewFile {
  path: string;
  language: string;
  hunks: SourceLine[][];
}

export interface ReviewDetail extends Omit<Review, "id" | "created_at"> {
  id?: number;
  created_at?: string;
  code: string;
  files: ReviewFile[];
  context?: {
    indexed: number;
    expanded: number;
    omitted: number;
    references: { path: string; line: number; reason: string }[];
  } | null;
}

export interface ReviewStats {
  total_reviews: number;
  average_score: number;
  issues_by_category: Record<string, number>;
  issues_by_severity: Record<string, number>;
  reviews_over_time: { date: string; score: number }[];
}

export interface User {
  id: number;
  email: string;
  created_at: string;
}
