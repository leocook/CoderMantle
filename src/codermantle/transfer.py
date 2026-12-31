"""Move an idle Episodic Memory 1.6 archive and SQLite index between homes.

Use a private, trusted volume. Hashes detect copy errors. The bundle contains
the full conversations and is neither encrypted nor authenticated.
"""

import ctypes
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from .paths import Layout

ARCHIVE = "conversation-archive"
INDEX = "conversation-index"
DB = INDEX + "/db.sqlite"
EXCLUDE = INDEX + "/exclude.txt"
MANIFEST = "manifest.json"


def _idle(root: Path) -> None:
    lock = root / "logs/episodic-memory-sync.lock"
    if lock.parent.is_symlink() or any(os.path.lexists(p) for p in (lock, str(lock) + ".lock")):
        raise ValueError("Check the sync lock. Close the clients and wait for sync to finish.")


def _fresh(path: Path) -> None:
    if os.path.lexists(path):
        raise ValueError(f"Destination exists. Refusing to overwrite {path}")


def _publish(source: Path, target: Path) -> None:
    _fresh(target)
    if sys.platform != "darwin":
        source.rename(target)
        return
    # RENAME_EXCL also protects a directory created just after preflight.
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    if rename(os.fsencode(source), os.fsencode(target), 4):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def _sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _files(root: Path):
    # Discover local files independently. Never use a manifest key as a path.
    for name in (ARCHIVE, INDEX):
        folder = root / name
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError(f"Missing or linked directory: {folder}")

    def walk(folder):
        for path in folder.iterdir():
            if path.is_symlink():
                raise ValueError("Archive contains a symlink")
            if path.is_dir():
                yield from walk(path)
            elif path.is_file():
                yield path.relative_to(root).as_posix()
            else:
                raise ValueError("Archive contains a special file")

    yield from walk(root / ARCHIVE)
    for path in (root / INDEX).iterdir():
        if path.is_symlink():
            raise ValueError("Index contains a symlink")
    for name in (DB, EXCLUDE):
        path = root / name
        if name == EXCLUDE and not path.exists():
            continue
        if not path.is_file():
            raise ValueError(f"Expected a regular file: {path}")
        yield name


def _copy(source: Path, target: Path) -> str:
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with source.open("rb") as src, target.open("xb") as dst:
        shutil.copyfileobj(src, dst, 1024 * 1024)
    times = source.stat()
    os.utime(target, ns=(times.st_atime_ns, times.st_mtime_ns))
    return _sha(target)


def _counts(root: Path, base: Path) -> list[int]:
    if not base.is_absolute() or base.name != ARCHIVE or ".." in base.parts:
        raise ValueError("Invalid previous archive root")
    uri = (root / DB).as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed")
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='exchanges' COLLATE NOCASE"
        ).fetchone():
            raise ValueError("Unexpected trigger on exchanges")
        rows = db.execute("SELECT count(*) FROM exchanges").fetchone()[0]
        missing = 0
        for (raw,) in db.execute("SELECT DISTINCT archive_path FROM exchanges"):
            if (
                not isinstance(raw, str)
                or not raw.startswith(str(base) + "/")
                or ".." in Path(raw).parts
            ):
                raise ValueError("Index refers to a path outside the original archive")
            if not (root / ARCHIVE / Path(raw).relative_to(base)).is_file():
                missing += 1
        return [rows, missing]


def _verify(package: Path) -> dict:
    manifest = package / MANIFEST
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Missing or linked transfer manifest")
    if {f.name for f in package.iterdir()} - {".DS_Store"} != {ARCHIVE, INDEX, MANIFEST}:
        raise ValueError("Unexpected entries in transfer directory")
    names = set(_files(package))
    if {p.name for p in (package / INDEX).iterdir()} - {"db.sqlite", "exclude.txt", ".DS_Store"}:
        raise ValueError("Unexpected files next to the SQLite snapshot")
    metadata = json.loads(manifest.read_bytes())
    hashes = metadata["sha256"]
    if metadata["format"] != 1 or not isinstance(hashes, dict) or hashes.keys() != names:
        raise ValueError("Unexpected transfer format or file list")
    if any(_sha(package / name) != hashes[name] for name in names):
        raise ValueError("Transfer checksum mismatch")
    if _counts(package, Path(metadata["archive"])) != metadata["counts"]:
        raise ValueError("Unexpected number of exchanges or missing archives")
    return metadata


def _inventory(root: Path) -> dict:
    result = {}
    for name in _files(root):
        info = (root / name).stat()
        result[name] = (info.st_size, info.st_mtime_ns, info.st_ino)
    return result


def _stage(directory: str) -> Path:
    stage = Path(directory) / "data"
    stage.mkdir(mode=0o700)
    if stage.stat().st_mode & 0o077:
        raise ValueError("Use storage that supports private directory permissions")
    for name in (ARCHIVE, INDEX):
        (stage / name).mkdir(mode=0o700)
    return stage


def _export(root: Path, package: Path) -> dict:
    _idle(root)
    _fresh(package)
    if not package.parent.is_dir():
        raise ValueError("Create the parent directory on a private volume first")
    before = _inventory(root)
    with tempfile.TemporaryDirectory(prefix=".memory-export-", dir=package.parent) as temp:
        stage = _stage(temp)
        with (
            closing(sqlite3.connect((root / DB).as_uri() + "?mode=ro", uri=True)) as source,
            closing(sqlite3.connect(stage / DB)) as dest,
        ):
            revision = source.execute("PRAGMA data_version").fetchone()
            source.backup(dest, pages=4096)
            if dest.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise ValueError("Could not consolidate the SQLite write-ahead log")
            for name in before:
                if name != DB and _copy(root / name, stage / name) != _sha(root / name):
                    raise ValueError("Archive copy failed verification")
            _idle(root)
            if (
                before != _inventory(root)
                or revision != source.execute("PRAGMA data_version").fetchone()
            ):
                raise ValueError("Source changed during export. Close all clients and retry.")
        metadata = {
            "format": 1,
            "archive": str(root / ARCHIVE),
            "counts": _counts(stage, root / ARCHIVE),
            "sha256": {name: _sha(stage / name) for name in before},
        }
        (stage / MANIFEST).write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        _publish(stage, package)
        return metadata


def _restore(root: Path, package: Path) -> dict:
    _idle(root)
    for folder in (ARCHIVE, INDEX):
        _fresh(root / folder)
    metadata = _verify(package)
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".memory-import-", dir=root.parent) as temp:
        stage = _stage(temp)
        for name in _files(package):
            if _copy(package / name, stage / name) != metadata["sha256"][name]:
                raise ValueError("Failed to verify imported file")
        # Index row counts cannot detect a vanished summary or exclusion list.
        if set(_files(stage)) != metadata["sha256"].keys():
            raise ValueError("Transfer file list changed during import")
        old = metadata["archive"]
        if old != str(root / ARCHIVE):
            with closing(sqlite3.connect(stage / DB)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                with db:
                    db.execute(
                        "UPDATE exchanges SET archive_path = ? || substr(archive_path,?)",
                        (str(root / ARCHIVE), len(old) + 1),
                    )
        if _counts(stage, root / ARCHIVE) != metadata["counts"]:
            raise ValueError("Failed to relocate the index")
        _idle(root)
        if not root.exists():
            _publish(stage, root)
        else:
            _publish(stage / ARCHIVE, root / ARCHIVE)
            try:
                _publish(stage / INDEX, root / INDEX)
            except BaseException:
                _publish(root / ARCHIVE, stage / ARCHIVE)
                raise
        return metadata


def run(layout: Layout, action: str, backup: Path) -> None:
    """Transfer only archived data. No clients, sync tasks or models are started."""
    root = layout.owned(layout.home / ".config/superpowers", leaf=True)
    if backup.parts and backup.parts[0] == "~":
        backup = layout.home.joinpath(*backup.parts[1:])
    if backup.is_symlink():
        raise ValueError("The backup path must not be a symlink")
    package = backup.resolve()
    if package.is_relative_to(root) or root.is_relative_to(package):
        raise ValueError("Keep the transfer bundle separate from the live memory directory")
    if action == "export":
        result = _export(root, package)
    elif action == "verify":
        result = _verify(package)
    elif action == "import":
        result = _restore(root, package)
    else:
        raise ValueError(f"Unknown transfer action: {action}")
    rows, missing = result["counts"]
    files = result["sha256"]
    summaries = sum(name.endswith("-summary.txt") for name in files)
    print(f"{action}: {rows} exchanges, {len(files)} files, {summaries} summary files")
    if missing:
        print(f"Warning: {missing} archive paths were already missing in the source index.")
