"""Inspect the Git index and optional Python archives. Never print captured secrets."""

from pathlib import Path, PurePosixPath
import json
import re
import subprocess
import sys
import tarfile
import zipfile

BLOCKED = {
    ".env",
    ".codex",
    ".pi",
    ".claude",
    ".config",
    ".agents",
    ".local",
    "private",
    "node_modules",
    "conversation-archive",
    "conversation-index",
    "transactions",
    "backups",
    "managed.json",
    "memory.json",
    ".git",
    "__pycache__",
    ".DS_Store",
}
PATTERNS = [
    rb"/(?:Users|home)/[^/\s]+/",
    rb"[a-zA-Z]:\\Users\\",
    rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----",
    rb"(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)[\w-]{18,}",
    rb"https?://[^/\s]+:[^/\s]+@",
    rb"(?i)(?:password|api[_-]?key|authorization|access[_-]?token)\s*[:=]\s*['\x22]?[a-z0-9_-]{20,}",
    rb"(?i)trusted_content_hash\s*=",
]
FORBIDDEN = re.compile(rb"(?i)\.(?:sqlite.*|db|jsonl|pem|key|env|log|pyc|bak|zip|tgz)$")


def inspect(name, body):
    p = PurePosixPath(name)
    if (
        p.is_absolute()
        or ".." in p.parts
        or set(p.parts) & BLOCKED
        or FORBIDDEN.search(name.encode())
        or p.name.startswith(".env")
    ):
        raise ValueError(f"Unexpected private or binary path: {name}")
    if b"\0" in body or any(re.search(pattern, body) for pattern in PATTERNS):
        raise ValueError(f"Potential private data in {name}")
    body.decode("utf-8")
    if p.name == "npm-lock.json":
        for item in json.loads(body)["packages"].values():
            url = item.get("resolved")
            if url and not (
                url.startswith("https://registry.npmjs.org/") and item.get("integrity")
            ):
                raise ValueError(f"Non-registry dependency in {name}")


def staged():
    index = subprocess.check_output(["git", "ls-files", "--stage", "-z"])
    for row in index.rstrip(b"\0").split(b"\0"):
        if not row:
            raise ValueError("Empty Git index")
        fields, name = row.split(b"\t", 1)
        mode, oid, stage = fields.split()
        if mode not in (b"100644", b"100755") or stage != b"0":
            raise ValueError("Refusing symbolic links, submodules or unresolved merges")
        yield name.decode(), subprocess.check_output(["git", "cat-file", "blob", oid])


def entries(path):
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as z:
            for f in z.infolist():
                if (f.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError(f.filename)
                if not f.is_dir():
                    yield f.filename, z.read(f)
    else:
        with tarfile.open(path) as t:
            for f in t:
                if f.isdir():
                    continue
                if not f.isfile():
                    raise ValueError(f.name)
                yield f.name, t.extractfile(f).read()


def scan(label, items):
    names = []
    for name, data in items:
        inspect(name, data)
        names.append(name)
    for required in (
        "codermantle/cli.py",
        "memory/npm-lock.json",
        "memory/probe.mjs",
        "pi/worker.mjs",
        "pi/episodic-memory.ts",
        "recommended/versions.lock",
        "recommended/AGENTS.md",
        "recommended/codex-entry.md",
        "THIRD_PARTY_NOTICES.md",
        "LICENSE",
    ):
        if not any(name.endswith(required) for name in names):
            raise ValueError(f"Missing {required}")
    print(f"{label}: checked {len(names)} files")


if __name__ == "__main__":
    scan("Git index", staged())
    for item in sys.argv[1:]:
        scan(Path(item).name, entries(Path(item)))
