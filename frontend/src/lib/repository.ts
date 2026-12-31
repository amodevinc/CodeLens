// Mirror the server policy before reading or transmitting any folder contents.
const excluded = new Set([
  "node_modules",
  "dist",
  "build",
  "coverage",
  "vendor",
  "target",
  "venv",
  "__pycache__",
  "generated",
  "third_party",
  "site-packages",
]);
const sensitive = /(^|[./_-])(secrets?|credentials?|private[-_]?key|tokens?|passwords?|env)([./_-]|$)/i;
const extensions = /\.(py|pyi|js|mjs|cjs|jsx|ts|tsx|mts|cts)$/;

export function eligible(path: string) {
  const parts = path.split("/");
  return (
    path.length <= 350 &&
    parts.length <= 30 &&
    extensions.test(path) &&
    !/[\\:\p{C}]/u.test(path) &&
    !sensitive.test(path) &&
    !/\.(min\.js|generated\.ts|bundle\.js)$/.test(path) &&
    parts.every((p) => p && !p.startsWith(".") && !excluded.has(p.toLowerCase()))
  );
}

export async function sourceFolder(files: File[]) {
  const sources: Record<string, string> = Object.create(null);
  let count = 0;
  let bytes = 0;
  const decoder = new TextDecoder("utf-8", { fatal: true });
  for (const file of files) {
    const path = file.webkitRelativePath.split("/").slice(1).join("/");
    if (!eligible(path) || file.size > 128 * 1024 || file.size + bytes > 8 * 1024 * 1024) continue;
    let text;
    try {
      text = decoder.decode(await file.arrayBuffer());
    } catch {
      continue;
    }
    if (text.includes("\0")) continue;
    sources[path] = text;
    bytes += file.size;
    count++;
    if (count === 2000) break;
  }
  if (!count) throw new Error("No eligible source files found.");
  return { name: files[0].webkitRelativePath.split("/")[0], count, sources, skipped: files.length - count };
}
