import type { ReviewDetail } from "./types";

// Match occurrences, not absolute positions. Moving a line should not create a
// second finding, and fixing one of two identical lines should count once.
function keys(review: ReviewDetail) {
  const text = new Map(
    review.files.flatMap((file) => file.hunks.flat().map((row) => [row.position, row.text.trim()] as const)),
  );
  return review.issues.map((issue) =>
    JSON.stringify([
      issue.path,
      issue.rule,
      issue.category,
      issue.title,
      text.get(issue.position ?? issue.line ?? -1) ?? issue.message,
    ]),
  );
}

export function compareReviews(before: ReviewDetail, after: ReviewDetail) {
  const remaining = keys(before);
  const added: number[] = [];
  keys(after).forEach((key, index) => {
    const match = remaining.indexOf(key);
    if (match < 0) added.push(index);
    else remaining.splice(match, 1);
  });
  return {
    previous: before.issues.length,
    gone: remaining.length,
    recurring: after.issues.length - added.length,
    added,
    changedEngine: before.source !== after.source || Boolean(before.context) !== Boolean(after.context),
  };
}
