"""Stage, pin and test the native runtime before any client receives it."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

from ..releases import pinned

PIN = pinned("memory")["commit"]
SKIP = "EPISODIC_MEMORY_SKIP_SUMMARIES"
PARTS = ("cli", "dist", "node_modules", "skills", "agents", "prompts")
MANIFESTS = (".codex-plugin/plugin.json", ".claude-plugin/plugin.json")
LOCK = Path(__file__).with_name("npm-lock.json")
PROBE = Path(__file__).with_name("probe.mjs")


def require(ok, message):
    if not ok:
        raise ValueError("Episodic Memory: " + message)


def node() -> Path:
    exe = shutil.which("node")
    require(exe, "Node.js is required")
    return Path(exe).resolve()


def sha(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def storage(home: Path) -> Path:
    root = home / ".config/superpowers"
    db = root / "conversation-index/db.sqlite"
    for p in (root, db.parent, root / "conversation-archive", root / "logs"):
        require(p.resolve() == p and (not p.exists() or p.is_dir()), f"unexpected directory {p}")
    require(
        not db.is_symlink() and (not db.exists() or db.is_file() and db.stat().st_nlink == 1),
        "unexpected database path",
    )
    return db


def contract(tree: Path) -> tuple:
    """Plugin registrations stay pinned even when compatible runtime code changes."""
    files = ("hooks/hooks.json", ".mcp.json", *MANIFESTS)
    for rel in files:
        file = tree / rel
        require(file.resolve() == file and file.is_file(), f"invalid native registration {rel}")
    fields = ("name", "mcpServers", "hooks", "skills", "agents", "commands")
    specs = [json.loads((tree / f).read_text()) for f in MANIFESTS]
    return (
        sha(tree / files[0]),
        sha(tree / files[1]),
        *[tuple(spec.get(k) for k in fields) for spec in specs],
    )


def seal(tree: Path) -> str:
    """Hash runtime code, dependencies and already warmed embedding weights."""
    digest = hashlib.sha256()
    for name in (*PARTS, "package.json", "package-lock.json"):
        root = tree / name
        if name in PARTS:
            require(root.resolve() == root and root.is_dir(), f"missing managed directory {name}")
            files = sorted(root.rglob("*"))
        else:
            require(root.is_file(), f"missing {name}")
            files = [root]
        for path in files:
            require(not path.is_symlink(), f"unexpected link in {name}")
            if path.is_dir():
                continue
            require(path.is_file(), f"unexpected entry in {name}")
            digest.update(os.fsencode(path.relative_to(tree)) + b"\0")
            digest.update(sha(path).encode())
    return digest.hexdigest()


def portable_bins(modules: Path):
    """Replace npm shims in this staging tree only. Codex ignores symlinked plugins."""
    require(modules.resolve() == modules and modules.is_dir(), "invalid node_modules")
    for f in modules.rglob("*"):
        if f.is_symlink():
            require(f.parent.name == ".bin", "unsupported symlink in node_modules")
            target = f.resolve(strict=True)
        elif f.parent.name == ".bin" and f.is_file() and f.stat().st_size < 2048:
            # Older macOS copies can contain shims with absolute launcher paths.
            s = f.read_bytes()
            if not (
                s.startswith(b"#!/bin/sh\nexec /")
                and b"/node_modules/" in s
                and s.endswith(b' "$@"\n')
            ):
                continue
            suffix = s.split(b"/node_modules/", 1)[1].removesuffix(b' "$@"\n').decode()
            target = (modules / suffix).resolve(strict=True)
        else:
            continue
        require(target.is_relative_to(modules) and target.is_file(), "launcher escapes its package")
        rel = shlex.quote(os.path.relpath(target, f.parent))
        f.unlink()
        with f.open("x") as out:
            out.write('#!/bin/sh\nexec "$(dirname "$0")"/' + rel + ' "$@"\n')
        f.chmod(0o755)


def metadata(db: Path):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        return (
            conn.execute(
                "select type, name, sql from sqlite_master where sql is not null order by name,type"
            ).fetchall(),
            conn.execute(
                "select harness, count(*) from exchanges group by harness order by harness"
            ).fetchall(),
        )


def probe(tree: Path, database: Path, *, full: bool):
    """Run upstream initialization against a disposable home, never the user's DB."""
    exe = node()
    with TemporaryDirectory(prefix="codermantle-probe-") as tmp:
        root = Path(tmp).resolve()
        db = root / "db.sqlite"
        before = None
        if full and database.exists():
            with (
                closing(
                    sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=20)
                ) as src,
                closing(sqlite3.connect(db)) as dst,
            ):
                src.backup(dst, pages=4096)
            before = metadata(db)
        env = {
            "HOME": str(root),
            "TMPDIR": str(root),
            "PATH": str(exe.parent) + ":/usr/bin:/bin",
            "EPISODIC_MEMORY_DB_PATH": str(db),
            "EPISODIC_MEMORY_CONFIG_DIR": str(root),
            SKIP: "1",
        }
        result = subprocess.run(
            [exe, PROBE, tree, *(["--full"] if full else [])],
            cwd=root,
            env=env,
            timeout=480,
            capture_output=True,
            text=True,
        )
        require(
            result.returncode == 0 and "compatibility ok" in result.stdout,
            "check Node ABI, SQLite, Pi parser and model availability",
        )
        if before is not None:
            require(metadata(db) == before, "schema or row counts would change; migrate separately")


def _dependencies(tree: Path, record: dict):
    package = tree / "package.json"
    lock = tree / "package-lock.json"
    modules = tree / "node_modules"
    require(not any(p.is_symlink() for p in [package, lock, modules]), "invalid dependency links")
    pkg = json.loads(package.read_text())
    if record["commit"] == PIN:
        pkg["dependencies"]["onnxruntime-common"] = "1.30.0"
        if not modules.exists():
            package.write_text(json.dumps(pkg, indent=2) + "\n")
            shutil.copyfile(LOCK, lock)
        require(lock.is_file() and sha(lock) == sha(LOCK), "pinned dependency lock mismatch")
    elif not lock.is_file():
        # A release without its own lock may reuse the reviewed one only when
        # it requests exactly the same runtime dependencies.
        pinned = json.loads(LOCK.read_text())["packages"][""]
        pkg["dependencies"].setdefault("onnxruntime-common", "1.30.0")
        require(
            pkg["dependencies"] == pinned["dependencies"]
            and pkg.get("optionalDependencies") == pinned.get("optionalDependencies"),
            "changed dependencies without a lock require review",
        )
        package.write_text(json.dumps(pkg, indent=2) + "\n")
        shutil.copyfile(LOCK, lock)
    if not modules.exists():
        npm = shutil.which("npm")
        require(npm, "npm is required for online installation")
        subprocess.run(
            [npm, "ci", "--omit=dev", "--ignore-scripts", "--no-audit", "--no-fund"],
            cwd=tree,
            timeout=900,
            check=True,
        )
        subprocess.run([npm, "rebuild", "better-sqlite3"], cwd=tree, timeout=480, check=True)
    portable_bins(modules)


def validate(tree: Path, record: dict):
    require(tree.resolve() == tree and tree.is_dir(), "invalid runtime directory")
    contract(tree)
    for name in ("package.json", *MANIFESTS):
        path = tree / name
        require(not path.is_symlink(), f"symlinked {name}")
        spec = json.loads(path.read_text())
        require(
            spec["name"] == "episodic-memory" and spec["version"] == record["tag"][1:],
            f"unexpected package version in {name}",
        )
    for rel in (
        "cli/episodic-memory.js",
        "cli/mcp-server-wrapper.js",
        "skills/remembering-conversations/SKILL.md",
        "agents/search-conversations.md",
        "dist/mcp-server.js",
        "dist/embeddings.js",
    ):
        require((tree / rel).is_file(), f"missing {rel}")
    for name, token in [("sync-cli", "skipSummaries"), ("sync", SKIP), ("parser", "omp")]:
        require(token in (tree / "dist" / f"{name}.js").read_text(), f"incompatible {name}")


def compatible(layout, tree: Path):
    """The cache may contain older records as well as freshly staged updates."""
    active = layout.alias("memory")
    if active.is_symlink():
        old = active.resolve(strict=True)
        require(contract(tree) == contract(old), "native hooks changed; review before upgrading")
        require(
            sha(old / "dist/embeddings.js") == sha(tree / "dist/embeddings.js"),
            "embedding implementation changed; review compatibility before upgrading",
        )


def prepare(layout, tree: Path, record: dict) -> None:
    """Only call on a new, verified staging checkout."""
    db = storage(layout.home)
    validate(tree, record)
    compatible(layout, tree)
    _dependencies(tree, record)
    probe(tree, db, full=True)
    record["digest"] = seal(tree)
