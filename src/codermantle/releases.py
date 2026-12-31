"""Fetch immutable sources and resolve stable GitHub releases."""

import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
from urllib.request import Request, urlopen

from .paths import Layout, PRESET, Tree
from .transactions import materialize, wire

PIN = tomllib.loads((PRESET / "versions.lock").read_text())
TAG = re.compile(r"v[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}")
WINDOW = 7


def pinned(key):
    return {k: PIN[key][k] for k in ("tag", "commit")}


def version(tag):
    if not TAG.fullmatch(tag):
        raise ValueError(f"Not a stable release: {tag}")
    return tuple(map(int, tag[1:].split(".")))


def pick(rows, *, now=None, requested=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    published = {
        r["tag_name"]: dt.datetime.fromisoformat(r["published_at"])
        for r in rows
        if r.get("published_at")
        and not r["draft"]
        and not r["prerelease"]
        and TAG.fullmatch(r["tag_name"])
    }
    if requested:
        target = "v" + requested.removeprefix("v")
        if target not in published:
            raise ValueError("Requested tag is not a published stable release")
        return target
    if not published:
        raise ValueError("No formal releases in response")
    return max(
        (v for v, day in published.items() if (now - day).days >= WINDOW), default=None, key=version
    )


def candidate(key, requested=None):
    url = "https://api.github.com/repos/" + PIN[key]["repo"] + "/releases?per_page=100"
    with urlopen(
        Request(
            url, headers={"Accept": "application/vnd.github+json", "User-Agent": "CoderMantle"}
        ),
        timeout=20,
    ) as resp:
        rows = json.load(resp)
    return pick(rows, requested=requested)


def git(path, *args):
    # Never let the calling project's Git directory or index leak into a checkout.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_OPTIONAL_LOCKS="0",
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="https:file",
    )
    result = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(path), *args],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if result.returncode:
        raise ValueError(f"git {args[0]} failed: {result.stderr[-350:].strip()}")
    return result.stdout.strip()


def upstream(key):
    return "https://github.com/" + PIN[key]["repo"] + ".git"


def resolve(layout, key, tag):
    version(tag)
    reference = "refs/tags/" + tag
    lines = git(layout.home, "ls-remote", upstream(key), reference, reference + "^{}").splitlines()
    refs = {ref: sha for sha, ref in (line.split() for line in lines)}
    if reference not in refs:
        raise ValueError(f"Missing upstream tag {tag}")
    rec = {"tag": tag, "commit": refs.get(reference + "^{}", refs[reference])}
    dest = layout.tree(key, rec)
    if any(d != dest for d in dest.parent.glob(tag + "-*")):
        raise ValueError(f"Upstream changed the pinned commit of {tag}")
    return rec


def verify(tree, key, record):
    if not (tree / ".git").is_dir() or (tree / ".git").is_symlink():
        raise ValueError(f"Missing repository: {tree}")
    if git(tree, "rev-parse", "HEAD") != record["commit"]:
        raise ValueError("Checkout does not match pinned commit")
    if key != "memory":
        if git(tree, "rev-parse", record["tag"] + "^{commit}") != record["commit"]:
            raise ValueError(f"Tag does not match commit: {key}")
        if git(tree, "status", "--porcelain", "--untracked-files=all"):
            raise ValueError(f"Local modifications in {tree}")
    elif git(
        tree,
        "status",
        "--porcelain",
        "--untracked-files=all",
        "--",
        "cli",
        "dist",
        "hooks",
        "skills",
        "agents",
        "prompts",
        ".codex-plugin",
        ".claude-plugin",
        ".mcp.json",
    ):
        raise ValueError("Memory runtime has local modifications")


def ensure(layout: Layout, key: str, record: dict, offline: Path | None = None):
    """Create or verify an inactive checkout. Switching is a separate transaction."""
    dest = layout.tree(key, record)
    if dest.exists():
        verify(dest, key, record)
        if key == "memory":
            saved = json.loads((dest / ".runtime.json").read_bytes())
            if not all(saved.get(k) == v for k, v in record.items()):
                raise ValueError("Memory metadata mismatch")
            record.update(saved)
            # An installation may be retried after a Node upgrade or data import.
            from .memory import runtime

            runtime.validate(dest, record)
            if runtime.seal(dest) != record["digest"]:
                raise ValueError("Cached runtime changed")
            runtime.probe(dest, runtime.storage(layout.home), full=True)
        return dest
    source = None
    if offline is not None:
        source = offline.resolve() / key / dest.name
        if source.resolve() != source or not (source / ".git").is_dir():
            raise ValueError(f"Trusted checkout required: {source}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        stage = Path(work) / "source"
        # Pin first, then check out. The memory baseline is a post-tag commit.
        special = key == "memory" and record["commit"] == PIN["memory"]["commit"]
        url = str(source) if source else upstream(key)
        if special:
            stage.mkdir()
            git(stage, "init", "--quiet", "--template=")
            git(stage, "fetch", "--depth=1", "--quiet", url, record["commit"])
            revision = "FETCH_HEAD"
        else:
            git(
                work,
                "clone",
                "--template=",
                "--no-local",
                "--no-checkout",
                "--quiet",
                "--branch",
                record["tag"],
                "--depth=1",
                url,
                str(stage),
            )
            revision = "HEAD"
        if git(stage, "rev-parse", revision) != record["commit"]:
            raise ValueError(f"Commit mismatch: {key}")
        git(stage, "checkout", "--quiet", "--detach", record["commit"])
        if key == "memory":
            from . import memory

            if source:
                for name in ["package.json", "package-lock.json"]:
                    (stage / name).write_bytes((source / name).read_bytes())
                materialize(stage / "node_modules", Tree(source / "node_modules"))
            memory.prepare(layout, stage, record)
            (stage / ".runtime.json").write_bytes(wire(record))
        verify(stage, key, record)
        stage.rename(dest)
    return dest
