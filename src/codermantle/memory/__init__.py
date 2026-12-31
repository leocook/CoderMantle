"""Optional local conversation memory. Only sync deliberately indexes user records."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess

from ..paths import Layout, Tree
from . import native, runtime
from .runtime import PARTS, SKIP, node, prepare, require, seal, storage, validate

__all__ = ["prepare", "targets", "audit", "sync"]
PI = Path(__file__).parent.parent / "integrations/pi"


def _pi(layout: Layout):
    return {
        layout.home / ".pi/agent/extensions/episodic-memory.ts": (
            PI / "episodic-memory.ts"
        ).read_bytes(),
        layout.data / "pi/worker.mjs": (PI / "worker.mjs").read_bytes(),
        layout.data / "pi/node": node(),
    }


def require_idle(layout: Layout) -> Path:
    db = storage(layout.home)
    lock = db.parent.parent / "logs/episodic-memory-sync.lock"
    require(
        not any(os.path.lexists(p) for p in [lock, str(lock) + ".lock"]),
        "wait for the active sync to finish",
    )
    return db


def targets(
    layout: Layout, tree: Path, record: dict, grant_read: bool
) -> dict[Path, bytes | Path | Tree]:
    """Return transaction targets. The caller owns commits and before-images."""
    db = require_idle(layout)
    validate(tree, record)
    require(seal(tree) == record["digest"], "runtime changed after staging")
    runtime.compatible(layout, tree)
    active = layout.alias("memory")
    if db.exists() and active.is_symlink() and active.resolve() != tree:
        # Rollbacks can select a cached version prepared against an older schema.
        runtime.probe(tree, db, full=True)
    codex, claude = native.hosts(layout.home, tree)
    result = {**native.settings(layout.home, grant_read), **_pi(layout)}
    for name in PARTS:
        # Codex fingerprints its whole plugin and skips plugins containing links.
        result[codex / name] = Tree(tree / name)
        link = claude / name
        dest = layout.alias("memory") / name
        require(
            not link.is_symlink() or link.readlink() == dest, f"unexpected Claude Code link {link}"
        )
        result[link] = dest
    for name in ["package.json", "package-lock.json"]:
        result[codex / name] = (tree / name).read_bytes()
    return result


def audit(layout: Layout, tree: Path, record: dict, *, doctor: bool = False) -> None:
    """A missing database before the first sync is expected."""
    db = storage(layout.home)
    alias = layout.alias("memory")
    require(alias.is_symlink() and alias.resolve() == tree, "wrong active runtime")
    validate(tree, record)
    codex, claude = native.hosts(layout.home, tree)
    require(seal(tree) == record["digest"] == seal(codex), "runtime integrity failure")
    for name in PARTS:
        part = claude / name
        require(
            part.is_symlink() and part.readlink() == alias / name, "Claude Code runtime changed"
        )
    for path, val in {**native.settings(layout.home, False), **_pi(layout)}.items():
        if isinstance(val, Path):
            require(path.is_symlink() and path.readlink() == val, "Node.js path changed")
        else:
            require(
                path.is_file() and path.read_bytes() == val,
                f"adapter or environment changed at {path}",
            )
    if db.exists():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=15)) as conn:
            conn.execute("select session_id,harness,archive_path from exchanges limit 0")
    if doctor:
        runtime.probe(tree, db, full=False)
        native.check_hook(layout.home)


def sync(layout: Layout) -> None:
    """Explicitly index the default Pi, Codex and Claude Code session directories."""
    storage(layout.home)
    lib = layout.data / "pi"
    env = {"HOME": str(layout.home), "PATH": os.environ["PATH"], SKIP: "1"}
    for key in (
        "TMPDIR",
        "CONVERSATION_SEARCH_EXCLUDE_PROJECTS",
        "EPISODIC_MEMORY_MAX_MESSAGE_BYTES",
        "EPISODIC_MEMORY_EMBED_THREADS",
        "EPISODIC_MEMORY_SUMMARIZER_GUARD",
        "EPISODIC_MEMORY_DISABLE_AUTO_SYNC",
    ):
        if key in os.environ:
            env[key] = os.environ[key]
    subprocess.run([lib / "node", lib / "worker.mjs", "startup"], env=env, cwd=lib, check=True)
