// Resolve the managed version once per job so a version switch cannot mix modules.
import fs from "node:fs";
import { homedir } from "node:os";
import { isAbsolute, join, relative, resolve, sep } from "node:path";
import { pathToFileURL } from "node:url";
import { createInterface } from "node:readline";
import { setTimeout as sleep } from "node:timers/promises";

process.umask(0o077);
process.env.EPISODIC_MEMORY_SKIP_SUMMARIES = "1";
const home = homedir();
const dist = fs.realpathSync(
  join(home, ".local/share/codermantle/episodic-memory/dist"),
);
const load = (id) => import(pathToFileURL(join(dist, id + ".js")).href);
const paths = await load("paths");
const { appendLogLine, getSyncLockPath } = await load("logging");
const op = process.argv[2];
console.log = () => {}; // Keep embedding progress and source paths out of output.
const archive = paths.getArchiveDir();
const check = (valid, message) => {
  if (!valid) throw new Error(message);
};
const inside = (folder, file) => {
  const rel = relative(folder, file);
  return rel && rel !== ".." && !rel.startsWith(".." + sep) && !isAbsolute(rel);
};

// Only sync creates storage. Read and search operations use an existing archive.
function storage() {
  const root = join(home, ".config/superpowers");
  const dbDir = join(root, "conversation-index");
  const db = join(dbDir, "db.sqlite");
  check(
    archive === join(root, "conversation-archive") && paths.getDbPath() === db,
    "Unexpected memory directory",
  );
  for (
    const p of [
      join(home, ".config"),
      root,
      archive,
      dbDir,
      join(root, "logs"),
      db,
    ]
  ) {
    const stat = fs.lstatSync(p, { throwIfNoEntry: false });
    if (stat) {
      check(
        !stat.isSymbolicLink() &&
          (p === db ? stat.isFile() && stat.nlink === 1 : stat.isDirectory()),
        "Unexpected memory path",
      );
    }
  }
}

// OMP traverses only message nodes. Bridge Pi's intervening model changes,
// tool calls, compactions and labels, keeping line numbers and branch parents.
// Archive visible user/assistant text only. Never edit the source session.
function projectPi(raw) {
  const parents = new Map();
  return raw.trimEnd().split("\n").map((line, index) => {
    const e = JSON.parse(line);
    if (!index) {
      check(e.type === "session" && e.id, "Invalid Pi session");
      return JSON.stringify({
        type: "session",
        id: e.id,
        cwd: e.cwd,
        timestamp: e.timestamp,
        version: e.version,
      });
    }
    const parentId = parents.get(e.parentId) ?? null;
    const role = e.message?.role;
    if (
      !e.id || e.type !== "message" || !["user", "assistant"].includes(role)
    ) {
      if (e.id) parents.set(e.id, parentId);
      return "{}";
    }
    const parts = e.message.content;
    const content = typeof parts === "string"
      ? parts
      : (Array.isArray(parts) ? parts : []).filter((x) =>
        x.type === "text" && typeof x.text === "string"
      ).map((x) => x.text).join("\n");
    parents.set(e.id, e.id);
    return JSON.stringify({
      type: "message",
      id: e.id,
      parentId,
      timestamp: e.timestamp,
      message: { role, content },
    });
  }).join("\n") + "\n";
}

async function piSync(api) {
  const source = join(home, ".pi/agent/sessions");
  if (!fs.existsSync(source)) return { indexed: 0, errors: 0 };
  check(fs.realpathSync(source) === source, "Unexpected Pi session directory");
  const excluded = new Set(paths.getExcludedProjects());
  const stage = fs.mkdtempSync(join(paths.getSuperpowersDir(), ".pi-stage-"));
  let failed = 0;
  try {
    for (const entry of fs.readdirSync(source, { withFileTypes: true })) {
      if (!entry.isDirectory() || excluded.has(entry.name)) continue;
      const project = entry.name;
      const dir = join(source, project);
      for (const file of fs.readdirSync(dir, { withFileTypes: true })) {
        if (!file.isFile() || !file.name.endsWith(".jsonl")) continue;
        const original = join(dir, file.name);
        const out = join(stage, project, file.name);
        const target = join(archive, project, file.name);
        try {
          const stat = fs.statSync(original);
          check(stat.nlink === 1, "Unexpected Pi session file");
          const dest = fs.lstatSync(join(archive, project), {
            throwIfNoEntry: false,
          });
          check(!dest || dest.isDirectory(), "Unexpected archive subdirectory");
          const prev = fs.lstatSync(target, { throwIfNoEntry: false });
          check(
            !prev || prev.isFile() && prev.nlink === 1,
            "Unexpected archive file",
          );
          if (
            fs.existsSync(target) && fs.statSync(target).mtimeMs >= stat.mtimeMs
          ) continue;
          if (api.shouldSkipConversation(original)) continue;
          const jsonl = projectPi(fs.readFileSync(original, "utf8"));
          fs.mkdirSync(join(stage, project), { recursive: true });
          fs.writeFileSync(out, jsonl);
          fs.utimesSync(
            out,
            stat.atimeMs / 1000,
            Math.ceil(stat.mtimeMs) / 1000,
          );
        } catch {
          failed++;
        }
      }
    }
    const r = await api.syncConversations(stage, archive, {
      skipSummaries: true,
    });
    return { indexed: r.indexed, errors: r.errors.length + failed };
  } finally {
    fs.rmSync(stage, { recursive: true, force: true });
  }
}

async function sync() {
  if (
    process.env.EPISODIC_MEMORY_DISABLE_AUTO_SYNC === "1" ||
    process.env.EPISODIC_MEMORY_SUMMARIZER_GUARD === "1"
  ) {
    appendLogLine("warn", "[pi] " + op + " disabled; summaries=skipped");
    process.exitCode = 2;
    return;
  }
  for (
    const p of [
      archive,
      join(paths.getSuperpowersDir(), "conversation-index"),
      join(paths.getSuperpowersDir(), "logs"),
    ]
  ) {
    fs.mkdirSync(p, { recursive: true, mode: 0o700 });
  }
  const api = await load("sync");
  const { acquireFileLock, releaseFileLock } = await load("file-lock");
  const stop = Date.now() + 180000;
  let lock = acquireFileLock(getSyncLockPath());
  while (!lock && Date.now() < stop) {
    // A startup scan can hold the lock while Pi finishes a turn.
    // Wait for it so this newly completed turn is not silently skipped.
    await sleep(600 + Math.random() * 500);
    lock = acquireFileLock(getSyncLockPath());
  }
  check(lock, "Shared sync lock timeout");
  try {
    if (!fs.existsSync(paths.getDbPath())) {
      (await load("db")).initDatabase().close();
    }
    let { indexed, errors } = await piSync(api);
    if (op === "startup") {
      for (const src of paths.getConversationSourceDirs(["claude", "codex"])) {
        const r = await api.syncConversations(src, archive, {
          skipSummaries: true,
        });
        errors += r.errors.length;
        indexed += r.indexed;
      }
    }
    if (errors) process.exitCode = 1;
    appendLogLine(
      errors ? "warn" : "info",
      "[pi] " + op + " indexed=" + indexed + " errors=" + errors +
        " summaries=skipped",
    );
  } finally {
    releaseFileLock(lock);
  }
}

function archived(name) {
  check(
    typeof name === "string" && isAbsolute(name) && name.endsWith(".jsonl"),
    "Provide an absolute .jsonl archive path from search",
  );
  const file = resolve(name);
  check(
    inside(archive, file) && fs.realpathSync(file) === file,
    "Only files inside the conversation archive are allowed",
  );
  const stat = fs.lstatSync(file);
  check(stat.isFile() && stat.nlink === 1, "Invalid archive file");
  return file;
}

async function read({ path, startLine = 1, endLine }) {
  const file = archived(path);
  check(Number.isSafeInteger(startLine) && startLine > 0, "Invalid startLine");
  if (endLine === undefined) endLine = startLine + 299;
  check(
    Number.isSafeInteger(endLine) && endLine >= startLine,
    "Invalid endLine",
  );
  const { formatConversationAsMarkdown } = await load("show");
  const stream = fs.createReadStream(file, {
    encoding: "utf8",
    flags: fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW,
  });
  const lines = [];
  let n = 0, bytes = 0;
  try {
    for await (
      const line of createInterface({ input: stream, crlfDelay: Infinity })
    ) {
      if (++n < startLine) continue;
      bytes += Buffer.byteLength(line);
      check(bytes <= 32 * 1024 * 1024, "Select a smaller line range");
      lines.push(line);
      if (n >= endLine) break;
    }
  } finally {
    stream.destroy();
  }
  check(lines.length, "No conversation in this range");
  const body = formatConversationAsMarkdown(lines.join("\n"));
  const notice = !stream.readableEnded && n >= endLine
    ? "\n[Read through line " + n + ". Request later lines if needed.]"
    : "";
  return body.length > 32000
    ? body.slice(0, 32000) + "\n[Truncated. Request a narrower line range.]"
    : body + notice;
}

async function search({ query, mode = "both", limit = 5 }) {
  check(
    typeof query === "string" && query.trim() && query.length <= 1024,
    "Invalid query",
  );
  check(
    ["vector", "both", "text"].includes(mode) && Number.isInteger(limit) &&
      limit >= 1 && limit <= 10,
    "Invalid search options",
  );
  const { searchConversations, formatResults } = await load("search");
  const hits = await searchConversations(query.trim(), { mode, limit });
  return formatResults(hits.filter((hit) => {
    try {
      archived(hit.exchange.archivePath);
      return true;
    } catch {
      return false;
    }
  }));
}

storage();
try {
  if (op === "sync" || op === "startup") await sync();
  else {
    check(op === "read" || op === "search", "Unsupported operation");
    const params = JSON.parse(fs.readFileSync(0, "utf8"));
    process.stdout.write(await (op === "read" ? read(params) : search(params)));
  }
} catch (err) {
  if (op === "sync" || op === "startup") {
    appendLogLine("error", "[pi] " + op + " failed; summaries=skipped");
  } else {
    process.stderr.write(
      String(err?.message || "Memory operation failed").slice(0, 260),
    );
  }
  process.exitCode = 1;
}
