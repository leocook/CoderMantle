"""Reversible path replacements under a per-user lock.

Stage all bytes before detaching any original. Before-images never leave
the private local state directory. A journal survives abrupt termination.
"""

import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Callable

from .paths import Layout, Tree, managed_path

Target = Path | bytes | Tree | None


def wire(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def fingerprint(path: Path) -> str:
    if path.is_symlink():
        return "link:" + os.readlink(path)
    if not path.exists():
        return "missing"
    if path.is_file():
        with path.open("rb") as f:
            return "file:" + hashlib.file_digest(f, "sha256").hexdigest()
    if not path.is_dir():
        raise ValueError(f"Not a regular file or directory: {path}")
    digest = hashlib.sha256()
    for child in sorted(path.iterdir()):
        digest.update(os.fsencode(child.name) + b"\0" + os.fsencode(fingerprint(child)) + b"\0")
    return "tree:" + digest.hexdigest()


def signature(value: Target) -> str:
    if value is None:
        return "missing"
    if isinstance(value, Path):
        return "link:" + str(value)
    if isinstance(value, Tree):
        return fingerprint(value.source)
    return "file:" + hashlib.sha256(value).hexdigest()


def original(path: Path, expected: str) -> Target:
    if fingerprint(path) != expected:
        raise ValueError(f"Backup differs or is missing: {path}")
    if path.is_symlink():
        return path.readlink()
    if path.is_dir():
        return Tree(path)
    if not path.exists():
        return None
    return path.read_bytes()


def materialize(dst: Path, value: Target) -> None:
    if value is None:
        return
    if isinstance(value, Path):
        dst.symlink_to(value)
    elif isinstance(value, Tree):
        if not value.source.is_dir() or value.source.is_symlink():
            raise ValueError("Invalid tree source")
        if sys.platform == "darwin":
            subprocess.run(["/bin/cp", "-cRp", value.source, dst], check=True)
        else:
            shutil.copytree(value.source, dst, symlinks=True)
    else:
        with dst.open("xb") as out:
            out.write(value)
            out.flush()
            os.fsync(out.fileno())


@contextlib.contextmanager
def locked(layout: Layout, *, recovery=False):
    layout.owned(layout.state, leaf=True).mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(layout.state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if os.path.lexists(layout.pending) and not recovery:
            raise ValueError("Unfinished transaction. Inspect 'codermantle recover' first.")
        yield
    finally:
        os.close(fd)


def journal(layout, txid):
    if not re.fullmatch("[A-Za-z0-9-]{1,64}", txid):
        raise ValueError("Invalid transaction ID")
    return layout.owned(layout.state / "transactions" / txid, leaf=True)


def recovery_plan(layout: Layout):
    payload = layout.owned(layout.pending, leaf=True).read_bytes()
    record = json.loads(payload)
    directory = journal(layout, record["id"])
    manifest = layout.owned(directory / "manifest.json", leaf=True)
    if payload != manifest.read_bytes():
        raise ValueError("Pending journal differs from its transaction manifest")
    paths = []
    for row in record["changes"]:
        relative = row["path"]
        if relative == str(layout.db.relative_to(layout.home)):
            path = layout.owned(layout.db, leaf=True)
        else:
            path = managed_path(layout, relative)
        if path in paths:
            raise ValueError("Duplicate recovery target")
        paths.append(path)
    for folder in ["before", "cancelled"]:
        layout.owned(directory / folder, leaf=True)
    return directory, record["changes"], paths


def _place(source: Path, target: Path):
    """Publish files without replacing anything created in the rename gap."""
    if source.is_symlink():
        target.symlink_to(source.readlink())
    elif source.is_file():
        os.link(source, target, follow_symlinks=False)
    else:
        source.rename(target)
        return
    source.unlink()


def _detach(path: Path, saved: Path, expected: str):
    path.rename(saved)
    # Another writer can replace a file between the last check and the rename.
    if fingerprint(saved) != expected:
        _place(saved, path)
        raise ValueError(f"Concurrent change: {path}")


def recover(layout: Layout):
    directory, changes, paths = recovery_plan(layout)
    # Validate every entry before changing even one path.
    work = []
    for i in reversed(range(len(paths))):
        row, path = changes[i], paths[i]
        saved = layout.owned(directory / "before" / str(i))
        actual = fingerprint(path)
        if actual == row["was"]:
            continue
        if actual not in ("missing", row["new"]) or fingerprint(saved) != row["was"]:
            raise ValueError(f"Recovery stopped to protect an external change: {path}")
        work.append((i, path, saved, row, actual))
    for i, path, saved, row, actual in work:
        layout.owned(path)
        if fingerprint(path) != actual:
            raise ValueError(f"Changed during recovery: {path}")
        if actual != "missing":
            _detach(path, directory / "cancelled" / str(i), actual)
        if row["was"] != "missing":
            _place(saved, path)
    layout.pending.unlink()


def change(
    layout: Layout,
    txid: str,
    updates: dict[Path, Target],
    verify: Callable[[], None],
    *,
    expected=None,
):
    directory = journal(layout, txid)
    directory.mkdir(parents=True, mode=0o700)
    for d in ["before", "after", "cancelled"]:
        (directory / d).mkdir(mode=0o700)
    changes = []
    for i, (path, value) in enumerate(updates.items()):
        layout.owned(path)
        was = fingerprint(path)
        if expected is not None and expected[path] != was:
            raise ValueError(f"Changed during planning: {path}")
        staged = directory / "after" / str(i)
        materialize(staged, value)
        if staged.is_file() and not staged.is_symlink() and was.startswith("file:"):
            staged.chmod(path.stat().st_mode & 0o777)
        new = signature(value)
        if fingerprint(staged) != new:
            raise ValueError(f"Staged copy failed verification: {path}")
        changes.append({"path": str(path.relative_to(layout.home)), "was": was, "new": new})
    payload = wire({"id": txid, "changes": changes})
    (directory / "manifest.json").write_bytes(payload)
    with tempfile.NamedTemporaryFile(dir=layout.state, delete=False) as fp:
        fp.write(payload)
        fp.flush()
        os.fsync(fp.fileno())
        temp = Path(fp.name)
    try:
        os.link(temp, layout.pending)
    finally:
        temp.unlink()
    try:
        for i, (path, row) in enumerate(zip(updates, changes)):
            layout.owned(path)
            if fingerprint(path) != row["was"]:
                raise ValueError(f"Concurrent change: {path}")
            if row["was"] == row["new"]:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if row["was"] != "missing":
                _detach(path, directory / "before" / str(i), row["was"])
            if row["new"] != "missing":
                _place(directory / "after" / str(i), path)
        verify()
        layout.pending.unlink()
    except BaseException:
        recover(layout)
        raise
