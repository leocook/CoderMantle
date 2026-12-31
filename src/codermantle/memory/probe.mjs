import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
import { createRequire } from "node:module";
import { writeFileSync } from "node:fs";
const base = resolve(process.argv[2]);
const load = async (id) =>
  import(pathToFileURL(resolve(base, "dist", id + ".js")).href);
const req = createRequire(resolve(base, "package.json"));
const paths = await load("paths");
assert.equal(paths.getDbPath(), process.env.EPISODIC_MEMORY_DB_PATH);
assert.equal(
  paths.getArchiveDir(),
  resolve(process.env.EPISODIC_MEMORY_CONFIG_DIR, "conversation-archive"),
);
const sync = await load("sync");
assert.equal(sync.buildSyncOptionsFromEnv(process.env).skipSummaries, true);
for (
  const [id, keys] of Object.entries({
    sync: ["syncConversations", "shouldSkipConversation"],
    logging: ["getSyncLockPath", "appendLogLine"],
    search: ["searchConversations", "formatResults"],
    show: ["formatConversationAsMarkdown"],
    paths: [
      "getExcludedProjects",
      "getConversationSourceDirs",
      "getSuperpowersDir",
      "getArchiveDir",
      "getDbPath",
    ],
    "file-lock": ["acquireFileLock", "releaseFileLock"],
    parser: ["parseConversation"],
  })
) {
  for (const k of keys) {
    assert.equal(typeof (await load(id))[k], "function", id + "." + k);
  }
}
const fixture = resolve(process.env.EPISODIC_MEMORY_CONFIG_DIR, "sample.jsonl");
const timestamp = "2026-01-01T10:00:00.000Z";
const data = [
  { type: "session", version: 3, id: "pi-test", timestamp, cwd: "/tmp" },
  ...["user", "assistant"].map((role, i) => ({
    type: "message",
    id: "id" + i,
    parentId: i ? "id0" : null,
    timestamp,
    message: {
      role,
      content: [{ type: "text", text: i ? "done" : "sample-message" }],
      timestamp: Date.parse(timestamp),
    },
  })),
];
writeFileSync(fixture, data.map((x) => JSON.stringify(x)).join("\n") + "\n");
const sample = await (await load("parser")).parseConversation(
  fixture,
  "sample",
  fixture,
);
assert(
  sample.some((x) =>
    x.harness === "omp" && x.userMessage.includes("sample-message")
  ),
  "Pi parser unavailable",
);
const db = (await load("db")).initDatabase();
assert.equal(db.prepare("pragma quick_check").pluck().get(), "ok");
db.close();
await import(pathToFileURL(req.resolve("@huggingface/transformers")).href);
if (process.argv.includes("--full")) {
  const emb = await (await load("embeddings")).generateEmbedding(
    "CoderMantle compatibility probe",
  );
  assert.equal(emb.length, 384);
}
console.log("compatibility ok");
