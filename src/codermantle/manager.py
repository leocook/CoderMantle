"""Plan installations, check ownership and switch all components together."""

import json
import os
from pathlib import Path
import shutil
import sys
from uuid import uuid4

from . import releases, skills, memory, shared
from .paths import Layout, managed_path
from .transactions import change, fingerprint, journal, original, signature, wire


def check_host(use_memory):
    if sys.platform != "darwin" or os.geteuid() == 0:
        raise ValueError("Run on macOS as a regular user (APFS required)")
    for exe in ["git", "codex", "claude", "pi"] + (["node", "npm"] if use_memory else []):
        if not shutil.which(exe):
            raise ValueError(f"Missing executable: {exe}")


def describe(records):
    return ", ".join(f"{k} {v['tag']} ({v['commit'][:12]})" for k, v in records.items())


def read_state(layout):
    if not layout.db.exists():
        raise ValueError("No installation. Preview with codermantle init.")
    state = json.loads(layout.db.read_bytes())
    if state["schema"] != 1 or set(state["current"]) not in (
        {"matt", "superpowers"},
        {"matt", "superpowers", "memory"},
    ):
        raise ValueError("Unsupported CoderMantle state")
    return state


def marketplace(layout: Layout, apply: bool):
    path = layout.owned(layout.marketplace, leaf=True)
    data = wire(
        {
            "name": "codermantle-memory",
            "owner": {"name": "CoderMantle"},
            "plugins": [
                {
                    "name": "episodic-memory",
                    "version": "1.6.0",
                    "source": {
                        "source": "url",
                        "url": releases.upstream("memory"),
                        "sha": releases.PIN["memory"]["commit"],
                    },
                }
            ],
        }
    )
    if path.exists() and path.read_bytes() != data:
        raise ValueError("Existing marketplace conflict")
    if apply and not path.exists():
        change(layout, uuid4().hex, {path: data}, lambda: None, expected={path: "missing"})
    print("Local marketplace:" if apply else "Preview: local marketplace", path.parent.parent)
    print("Register both native plugins separately. Keep clients closed until setup is complete.")


def preview(layout, with_memory, grant_read):
    tables = skills.pinned_tables()
    skills.check_conflicts(layout, tables)
    targets = skills.targets(layout, tables)
    for key in tables:
        targets[layout.alias(key)] = layout.tree(key, releases.pinned(key))
    shared = {layout.home / ".codex/AGENTS.md", layout.home / ".claude/CLAUDE.md"}
    if with_memory:
        targets[layout.alias("memory")] = layout.tree("memory", releases.pinned("memory"))
        targets[layout.home / ".pi/agent/extensions/episodic-memory.ts"] = None
        targets[layout.data / "pi/node"] = None
        targets[layout.data / "pi/worker.mjs"] = None
    for p in targets:
        layout.owned(p)
        if os.path.lexists(p) and p not in shared:
            raise ValueError(f"Already exists. No takeover: {p}")
    print("Preview: recommended preset for Codex, Claude Code and Pi")
    print("  Matt 1.3.2 (27 skills), Superpowers 7.1.0 (16 explicit commands), fallback 6.3.0")
    print("  Shared rules:", layout.config / "AGENTS.md")
    for p in sorted(shared | {layout.home / ".pi/agent/AGENTS.md"}):
        print("  Append to" if p.exists() else "  Create", p)
    for root in (".agents/skills", ".claude/skills"):
        print("  Create 43 links in", layout.home / root)
    print("  Versions and manual shortcuts:", layout.data)
    print("  Local state and backups:", layout.state)
    if with_memory:
        print("  Opt-in: shared local history across all projects. Automatic summaries disabled.")
        print(
            "  Changes .codex/.env, .claude/settings.json, two registered plugin runtimes and Pi extension."
        )
        print("  Review the SessionStart hook in Codex /hooks after installation.")
        if grant_read:
            print(
                "  Allow Claude search + read tools. Read permission is not restricted to archive paths."
            )
    else:
        print("  Memory: off. No native plugin or session changes.")
    if with_memory:
        shared.update({layout.home / ".codex/.env", layout.home / ".claude/settings.json"})
    return {p: fingerprint(layout.owned(p, leaf=True)) for p in shared}


def inspect(layout, records):
    tables = {}
    for key, record in records.items():
        path = layout.tree(key, record)
        releases.verify(path, key, record)
        if key != "memory":
            tables[key] = skills.inspect_tree(key, path, record)
    skills.check_conflicts(layout, tables)
    return tables


def audit(layout, state, *, doctor=False, repair=False):
    records = state["current"]
    tables = inspect(layout, records)
    missing = {}
    for rel, row in state["files"].items():
        path = managed_path(layout, rel)
        if rel in shared.FILES:
            shared.checked(path, rel, state["grant_read"])
            continue
        if path == layout.config / "AGENTS.md" and path.is_file() and not path.is_symlink():
            continue  # User-editable rules.
        if (
            repair
            and not os.path.lexists(path)
            and row["digest"].startswith("link:" + str(layout.data / "manual") + "/")
        ):
            missing[path] = Path(row["digest"][5:])
            continue
        if fingerprint(path) != row["digest"]:
            raise ValueError(f"Managed path changed: {path}. Resolve it before proceeding.")
    for key, rec in records.items():
        if layout.alias(key).resolve() != layout.tree(key, rec):
            raise ValueError(f"Incorrect active version: {key}")
    for path, value in skills.targets(layout, tables).items():
        if path in missing or path == layout.config / "AGENTS.md":
            continue
        if fingerprint(path) != signature(value) or (
            isinstance(value, Path) and not value.exists()
        ):
            raise ValueError(f"Invalid skill or client entry: {path}")
    if "memory" in records:
        rec = records["memory"]
        memory.audit(layout, layout.tree("memory", rec), rec, doctor=doctor)
    return tables, missing


def restore_value(layout, row):
    ref = row["backup"]
    if not ref:
        return None
    folder, index, was = ref
    if type(index) is not int or index < 0:
        raise ValueError("Invalid backup reference")
    return original(layout.owned(journal(layout, folder) / "before" / str(index)), was)


def _switch(layout, prior, records, history, grant_read, initial=None):
    tables = inspect(layout, records)
    desired = skills.targets(layout, tables)
    for key, record in records.items():
        desired[layout.alias(key)] = layout.tree(key, record)

    if "memory" in records:
        rec = records["memory"]
        extra = memory.targets(layout, layout.tree("memory", rec), rec, grant_read)
        desired.update(extra)
    txid = uuid4().hex
    files = {}
    updates = {}
    expected = {}
    old = prior["files"] if prior else {}
    watching = {}
    for path, value in desired.items():
        rel = str(path.relative_to(layout.home))
        managed_path(layout, rel)
        previous = old.get(rel)
        before = fingerprint(path)
        if previous and rel in shared.FILES:
            # Component switches never rewrite a shared file or claim later edits.
            # Keep its install-time digest and before-image for selective removal.
            if before != signature(value):
                raise ValueError(f"Shared configuration changed during planning: {path}")
            watching[path] = before
            files[rel] = previous
            continue
        if previous and path == layout.config / "AGENTS.md":
            files[rel] = previous
            continue
        if previous:
            if before != previous["digest"]:
                raise ValueError(f"External modification: {path}")
        elif initial is not None and path in initial:
            if before != initial[path]:
                raise ValueError(f"Instructions changed during setup: {path}")
        elif before != "missing":
            raise ValueError(f"Refusing to replace {path}")
        new = signature(value)
        backup = previous["backup"] if previous else None
        if new != before:
            if before != "missing" and (not previous or previous.get("unchanged")):
                backup = [txid, len(updates), before]
            updates[path] = value
            expected[path] = before
        files[rel] = {
            "digest": new,
            "backup": backup,
            "unchanged": new == before and (not previous or previous.get("unchanged", False)),
        }
    for rel, row in old.items():
        if rel not in files and not row.get("unchanged"):
            if rel in shared.FILES:
                raise ValueError(f"Cannot drop a shared file during a component switch: {rel}")
            p = managed_path(layout, rel)
            expected[p] = row["digest"]
            updates[p] = restore_value(layout, row)
    state = dict(schema=1, current=records, history=history, grant_read=grant_read, files=files)
    updates[layout.db] = wire(state)
    expected[layout.db] = signature(wire(prior)) if prior else "missing"

    def verify():
        audit(layout, state)
        for path, digest in watching.items():
            if fingerprint(path) != digest:
                raise ValueError(f"Concurrent change: {path}")

    change(layout, txid, updates, verify, expected=expected)
    print("Active:", describe(records))
    if "memory" in records:
        print(
            "Review SessionStart in Codex /hooks. Run codermantle doctor, then codermantle sync memory."
        )
    print("Restart the clients to pick up changes.")


def initialize(layout, opts):
    if opts.grant_read and not opts.memory:
        raise ValueError("--grant-read requires --memory")
    if layout.db.exists():
        state = read_state(layout)
        if (
            opts.memory
            and "memory" not in state["current"]
            or opts.grant_read
            and not state["grant_read"]
        ):
            raise ValueError("Changing installation mode needs a reviewed uninstall and re-install")
        audit(layout, state)
        print("Already configured. No changes.")
        return
    initial = preview(layout, opts.memory, opts.grant_read)
    if not opts.apply:
        return
    check_host(opts.memory)
    if opts.memory:
        from .memory import native

        codex, claude = native.hosts(
            layout.home,
            layout.home / ".codex/plugins/cache/episodic-memory-dev/episodic-memory/1.6.0",
        )
        native.settings(layout.home, opts.grant_read)
        for root in [codex, claude]:
            parts = (
                (*native.PARTS, "package.json", "package-lock.json")
                if root == codex
                else native.PARTS
            )
            for part in parts:
                path = layout.owned(root / part, leaf=True)
                initial[path] = fingerprint(path)
    current = {k: releases.pinned(k) for k in ("matt", "superpowers")}
    fallback = releases.pinned("fallback")
    if opts.memory:
        current["memory"] = releases.pinned("memory")
    for key, rec in [("superpowers", fallback), *current.items()]:
        print("Preparing", key, rec["tag"], flush=True)
        releases.ensure(layout, key, rec, opts.offline)
    _switch(layout, None, current, [{**current, "superpowers": fallback}], opts.grant_read, initial)


def uninstall(layout, state, apply):
    if "memory" in state["current"]:
        memory.require_idle(layout)
    updates = {}
    expected = {}
    for rel, row in state["files"].items():
        if row.get("unchanged"):
            continue
        path = managed_path(layout, rel)
        if rel in shared.FILES:
            raw = shared.checked(path, rel, state["grant_read"])
            expected[path] = signature(raw)
            before = restore_value(layout, row)
            if before is not None and not isinstance(before, bytes):
                raise ValueError(f"Invalid shared file backup: {path}")
            # Restore the exact original bytes only if nothing else has changed.
            updates[path] = (
                before
                if expected[path] == row["digest"]
                else shared.remove(path, rel, raw, before, state["grant_read"])
            )
            continue
        if fingerprint(path) != row["digest"]:
            if path == layout.config / "AGENTS.md" and path.is_file() and not path.is_symlink():
                print("Keeping customized rules:", path)
                continue
            raise ValueError(f"Keeping changed file. Resolve before uninstall: {path}")
        updates[path] = restore_value(layout, row)
        expected[path] = row["digest"]
    print(
        f"Restore or remove {len(updates)} managed paths. Keep backups, versions and all conversation data."
    )
    if "memory" in state["current"]:
        print(
            "Native plugins stay registered. Disable them before restarting clients to avoid upstream summary defaults."
        )
    if apply:
        updates[layout.db] = None
        expected[layout.db] = signature(wire(state))
        change(layout, uuid4().hex, updates, lambda: None, expected=expected)
        print("Uninstalled managed entries.")


def rollback(layout, state, component, apply):
    cur = state["current"]
    hist = state["history"]
    if component == "memory":
        idx = next(
            (i for i in reversed(range(len(hist))) if hist[i]["memory"] != cur["memory"]), None
        )
        if idx is None:
            raise ValueError("No previous managed memory release")
        rec = hist[idx]["memory"]
        target = {**cur, "memory": rec}
        candidates = hist[:idx] + [{**r, "memory": rec} for r in hist[idx:]]
        remaining = []
        for item in candidates:
            if not remaining or item != remaining[-1]:
                remaining.append(item)
        if remaining and remaining[-1] == target:
            remaining.pop()
    else:
        if not hist:
            raise ValueError("No earlier version snapshot")
        target, remaining = hist[-1], hist[:-1]
    print("Rollback target:", describe(target))
    if apply:
        _switch(layout, state, target, remaining, state["grant_read"])


def upgrade(layout, state, component, requested, apply):
    cur = state["current"]
    changes = {}
    for key in cur if component == "all" else [component]:
        tag = releases.candidate(key, requested)
        print(f"{key}: {cur[key]['tag']} -> candidate {tag or '(none)'}")
        if tag and releases.version(tag) > releases.version(cur[key]["tag"]):
            changes[key] = tag
            print(f"https://github.com/{releases.PIN[key]['repo']}/releases/tag/{tag}")
    if not changes or not apply:
        return
    if not sys.stdin.isatty() or input("Apply these updates? [y/N] ").strip().lower() not in (
        "y",
        "yes",
    ):
        print("Not confirmed. No changes.")
        return
    target = dict(cur)
    for key, tag in changes.items():
        rec = releases.resolve(layout, key, tag)
        releases.ensure(layout, key, rec)
        target[key] = rec
    _switch(layout, state, target, state["history"] + [cur], state["grant_read"])
