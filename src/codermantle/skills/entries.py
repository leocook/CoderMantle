"""Plan client instructions and explicit shortcuts, with no writes or downloads."""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path

from ..paths import PRESET, Layout
from .catalog import PLUGINS

Tables = dict[str, dict[str, str]]
_START = b"<!-- codermantle:start -->"
_END = b"<!-- codermantle:end -->"
_POLICY = b"policy:\n  allow_implicit_invocation: false\n"


def _commands(tables: Tables) -> dict[str, str]:
    names = tables["superpowers"]
    if "superpowers" in names:
        raise ValueError("The superpowers entry is reserved for the workflow selector")
    commands = {"superpowers": "using-superpowers", **{n: n for n in sorted(names)}}
    collisions = commands.keys() & tables["matt"].keys()
    if collisions:
        raise ValueError(f"Conflicting skill names: {sorted(collisions)}")
    return commands


def manual(tables: Tables) -> str:
    """List explicit invocation syntax in Codex, Claude Code and Pi order."""
    return "\n".join(
        f"${name}  /{name}  /skill:{name}  -> {target}"
        for name, target in _commands(tables).items()
    )


def _shortcut(name: str, target: str) -> bytes:
    action = (
        "Choose the appropriate phase for the user's request."
        if target == "using-superpowers"
        else "Enter this phase directly. Reuse the user's confirmed decisions."
    )
    if target == "diagnosing-superpowers":
        action += " Only inspect sessions the user explicitly identifies."
    return f"""---
name: {name}
description: "Explicit Superpowers shortcut for {target}."
disable-model-invocation: true
---

Read and follow the original file for this request using local file tools:

`~/.local/share/codermantle/superpowers/skills/{target}/SKILL.md`

{action} Respect the original scope and arguments. Resolve relative files
from the original directory and follow related Superpowers skills there
directly. Evaluate the next independent request separately.
""".encode()


def _existing(path: Path) -> bytes:
    if path.resolve() != path or (path.exists() and not path.is_file()):
        raise ValueError(f"Unexpected configuration path: {path}")
    return path.read_bytes() if path.exists() else b""


def instruction_block(path: Path, text: bytes) -> bytes:
    content = (
        (PRESET / "codex-entry.md").read_bytes()
        if path.name == "AGENTS.md"
        else b"@~/.config/codermantle/AGENTS.md"
    )
    block = b"\n".join((_START, content.strip(), _END))
    crlf = block.replace(b"\n", b"\r\n")
    return crlf if crlf in text else block


def instructions(path: Path, text: bytes) -> bytes:
    block = instruction_block(path, text)
    if _START in text or _END in text:
        if text.count(_START) != 1 or text.count(_END) != 1 or block not in text:
            raise ValueError(f"Check the existing CoderMantle block in {path}")
        return text
    if b".config/codermantle/AGENTS.md" in text:
        raise ValueError(f"Found an existing unmarked workflow reference in {path}")
    return text + (b"\n\n" if text else b"") + block + b"\n"


def check_conflicts(layout: Layout, tables: Tables) -> None:
    """Check extra discovery paths and standalone plugin registrations."""
    home = layout.home
    names = tables["matt"].keys() | _commands(tables).keys()
    managed = {".agents/skills", ".claude/skills"}
    upstream = (layout.versions / "superpowers", layout.alias("superpowers"))
    for folder in (*sorted(managed), ".codex/skills", ".pi/agent/skills", ".claude/commands"):
        root = home / folder
        if root.resolve() != root or (root.exists() and not root.is_dir()):
            raise ValueError(f"Unexpected discovery directory: {root}")
        if root.exists():
            for path in root.iterdir():
                if path.is_symlink() and any(path.resolve().is_relative_to(p) for p in upstream):
                    raise ValueError(f"Superpowers sources are directly discoverable: {path}")
        if folder in managed:
            continue
        for name in sorted(names):
            path = root / (name + ".md" if folder == ".claude/commands" else name)
            if os.path.lexists(path):
                raise ValueError(f"Another command is already installed: {path}")

    codex = _existing(home / ".codex/config.toml")
    claude = _existing(home / ".claude/settings.json")
    settings = json.loads(claude or b"{}")
    if not isinstance(settings, dict):
        raise ValueError("Expected a Claude Code settings object")
    registries = {
        "Codex": tomllib.loads(codex.decode()).get("plugins", {}),
        "Claude Code": settings.get("enabledPlugins", {}),
    }
    for client, plugins in registries.items():
        if not isinstance(plugins, dict):
            raise ValueError(f"Invalid plugin settings for {client}")
        for plugin, settings in plugins.items():
            if plugin.partition("@")[0] in PLUGINS.values():
                enabled = settings.get("enabled") if isinstance(settings, dict) else settings
                if enabled is not False:
                    raise ValueError(f"Conflicting plugin in {client}: {plugin}")


def targets(layout: Layout, tables: Tables) -> dict[Path, bytes | Path]:
    """Return desired file bytes or symlink destinations for validated tables."""
    home = layout.home
    rules = layout.config / "AGENTS.md"
    codex = home / ".codex/AGENTS.md"
    claude = home / ".claude/CLAUDE.md"
    result: dict[Path, bytes | Path] = {
        rules: (PRESET / "AGENTS.md").read_bytes(),
        codex: instructions(codex, _existing(codex)),
        claude: instructions(claude, _existing(claude)),
        home / ".pi/agent/AGENTS.md": rules,
    }
    roots = (home / ".agents/skills", home / ".claude/skills")
    for name, relative in tables["matt"].items():
        for root in roots:
            result[root / name] = layout.alias("matt") / relative
    for name, target in _commands(tables).items():
        folder = layout.data / "manual" / name
        result[folder / "SKILL.md"] = _shortcut(name, target)
        result[folder / "agents/openai.yaml"] = _POLICY
        for root in roots:
            result[root / name] = folder
    return result
