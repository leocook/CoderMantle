"""Command-line boundary. Installation and removal are previews unless explicitly applied."""

import argparse
from contextlib import nullcontext
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

from . import __version__, manager, memory, skills, transfer
from .paths import Layout
from .transactions import change, locked, recover, recovery_plan


def allow_apply(p):
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview only (default)")
    mode.add_argument("--apply", action="store_true", help="Perform the displayed operation")


def parser():
    app = argparse.ArgumentParser(
        prog="codermantle",
        description="Manage shared skills and optional local memory for Codex, Claude Code and Pi.",
    )
    app.add_argument("--version", action="version", version="%(prog)s " + __version__)
    cmds = app.add_subparsers(dest="command")
    init = cmds.add_parser("init", help="Preview or install the recommended preset")
    allow_apply(init)
    init.add_argument(
        "--memory",
        action="store_true",
        help="Integrate registered native plugins and enable shared history",
    )
    init.add_argument(
        "--grant-read",
        action="store_true",
        help="Pre-authorize Claude search and read tools (not limited to archive files)",
    )
    init.add_argument(
        "--offline",
        type=Path,
        metavar="DIR",
        help="Use trusted version checkouts. Model downloads may still need a network.",
    )
    for name, helptext in [
        ("status", "Show active versions and rollback target"),
        ("manual", "List manual shortcut syntax"),
        ("doctor", "Validate entries, runtimes and hook trust"),
        ("uninstall", "Restore managed paths, retaining history"),
        ("recover", "Undo an interrupted transaction"),
        ("sync", "Repair missing manual links, or explicitly sync memory"),
        ("rollback", "Return to an earlier version snapshot"),
        ("check", "Look up official releases without changing the installation"),
        ("update", "Update eligible components after interactive confirmation"),
    ]:
        p = cmds.add_parser(name, help=helptext)
        if name in ("uninstall", "recover", "rollback"):
            allow_apply(p)
        if name in ("check", "update"):
            p.add_argument(
                "component",
                nargs="?",
                choices=["all", "matt", "superpowers", "memory"],
                default="all",
            )
        if name in ("sync", "rollback"):
            p.add_argument("component", nargs="?", choices=["memory"], default=None)
        if name == "update":
            p.add_argument(
                "--version",
                help="Select a newer official release for one component, bypassing the 7-day window",
            )
    mem = cmds.add_parser("memory", help="Prepare the native marketplace or move an idle archive")
    actions = mem.add_subparsers(dest="action", required=True)
    allow_apply(
        actions.add_parser("marketplace", help="Prepare the pinned local Claude marketplace")
    )
    for verb in ("export", "verify", "import"):
        actions.add_parser(verb, help=verb.capitalize() + " a private archive").add_argument(
            "backup", type=Path
        )
    return app


def dispatch(layout, opts):
    cmd = opts.command or "status"
    apply = getattr(opts, "apply", False)
    if cmd == "recover":
        if not layout.pending.exists():
            print("No unfinished transaction.")
            return
        directory, _, paths = recovery_plan(layout)
        print("Pending transaction:", directory)
        for path in paths:
            print("  Review:", path)
        if apply:
            recover(layout)
            print("Previous state restored.")
        return
    if layout.pending.exists():
        raise ValueError("Interrupted operation. Run codermantle recover first.")
    if cmd == "init":
        return manager.initialize(layout, opts)
    if cmd == "memory":
        if opts.action == "marketplace":
            return manager.marketplace(layout, apply)
        return transfer.run(layout, opts.action, opts.backup)
    if cmd == "status" and not layout.db.exists():
        print("Not installed. Run codermantle init to preview.")
        return
    state = manager.read_state(layout)
    current = state["current"]
    if cmd == "status":
        print("Active:", manager.describe(current))
        if state["history"]:
            print("Rollback:", manager.describe(state["history"][-1]))
        if "memory" in current:
            prev = next(
                (
                    s["memory"]["tag"]
                    for s in reversed(state["history"])
                    if s["memory"] != current["memory"]
                ),
                None,
            )
            print("Memory rollback:", prev or "none")
        return
    component = getattr(opts, "component", None)
    if component == "memory" and "memory" not in current:
        raise ValueError("Memory is not enabled")
    if cmd == "uninstall":
        return manager.uninstall(layout, state, apply)
    if cmd == "check":
        return manager.upgrade(layout, state, component, None, False)
    repairing = cmd == "sync" and not component
    tables, missing = manager.audit(layout, state, doctor=cmd == "doctor", repair=repairing)
    if cmd == "doctor":
        print(
            f"OK: {len(tables['matt'])} Matt skills, {len(tables['superpowers']) + 1} manual Superpowers entries."
        )
        if "memory" in current:
            print(
                "Native plugins, Pi adapter and hook trust verified. Automatic summaries disabled."
            )
    elif cmd == "manual":
        print(skills.manual(tables))
    elif cmd == "rollback":
        manager.rollback(layout, state, component, apply)
    elif cmd == "update":
        if opts.version and component == "all":
            raise ValueError("Select one component with --version")
        manager.upgrade(layout, state, component, opts.version, True)
    elif repairing:
        if missing:
            change(
                layout,
                uuid4().hex,
                missing,
                lambda: manager.audit(layout, state),
                expected=dict.fromkeys(missing, "missing"),
            )
        print(f"Restored {len(missing)} manual links.")
    elif cmd == "sync":
        memory.sync(layout)
        print("Local history sync complete. Automatic summaries disabled.")


def main(argv=None):
    opts = parser().parse_args(argv)
    mask = os.umask(0o077)
    try:
        layout = Layout(Path.home().resolve())
        layout.check()
        writing = (
            getattr(opts, "apply", False)
            or opts.command in ("update", "sync")
            or getattr(opts, "action", None) == "import"
        )
        with locked(layout, recovery=opts.command == "recover") if writing else nullcontext():
            dispatch(layout, opts)
        return 0
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        sqlite3.Error,
        EOFError,
    ) as exc:
        print("Stopped:", exc, file=sys.stderr)
        return 1
    finally:
        os.umask(mask)
