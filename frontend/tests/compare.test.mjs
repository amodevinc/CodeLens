import test from "node:test";
import assert from "node:assert/strict";
import { compareReviews } from "../src/lib/compare.ts";

function review(...rows) {
  return {
    source: "rule_based",
    files: [{ hunks: [rows.map(([position, text]) => ({ position, text }))] }],
    issues: rows.map(([position, , path = "foo.js"]) => ({ position, path, rule: "use-isnan" })),
  };
}

test("moved lines still match, repeated identical lines count separately", () => {
  const before = review([5, "x === NaN"], [9, "x === NaN"], [10, "v === NaN"]);
  const after = review([15, "  x === NaN"], [19, "z === NaN"], [20, "v === NaN", "other.js"]);
  assert.deepEqual(compareReviews(before, after), {
    previous: 3,
    recurring: 1,
    gone: 2,
    added: [1, 2],
    changedEngine: false,
  });
});

test("changing providers marks the comparison", () => {
  const after = { ...review(), source: "openai" };
  assert.equal(compareReviews(review(), after).changedEngine, true);
});
