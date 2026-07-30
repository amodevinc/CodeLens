export interface Issue {
  category: string;
  severity: "low" | "medium" | "high";
  line: number | null;
  message: string;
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
