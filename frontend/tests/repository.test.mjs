import assert from "node:assert/strict";
import test from "node:test";
import { eligible, sourceFolder } from "../src/lib/repository.ts";

test("filter ineligible paths before reading any file contents", async () => {
  const paths = [
    "a/.env.ts",
    "../a.js",
    "node_modules/dep.ts",
    "x/credentials.py",
    "build/foo.js",
    "config.yaml",
  ];
  let opened = 0;
  const files = [...paths, "src/math.py"].map((path) => ({
    webkitRelativePath: "demo/" + path,
    size: 4,
    arrayBuffer: async () => {
      opened++;
      return new TextEncoder().encode("pass").buffer;
    },
  }));
  const folder = await sourceFolder(files);
  assert.equal(opened, 1);
  assert.equal(folder.skipped, 6);
  assert.equal(folder.sources["src/math.py"], "pass");
  assert.ok(eligible("src/sample.test.tsx"));
});
