"""Resolve paths per invocation. Never store a developer's home in a preset."""

import os
import re
from pathlib import Path
from dataclasses import dataclass

PRESET = Path(__file__).parent / "presets/recommended"
NAMES = {"matt": "mattpocock-skills", "superpowers": "superpowers", "memory": "episodic-memory"}


@dataclass(frozen=True)
class Tree:
    source: Path


@dataclass(frozen=True)
class Layout:
    home: Path

    def __post_init__(self):
        if (
            not self.home.is_absolute()
            or self.home.resolve() != self.home
            or self.home == Path("/")
        ):
            raise ValueError("Use an absolute, physical user home")

    @property
    def config(self):
        return self.home / ".config/codermantle"

    @property
    def data(self):
        return self.home / ".local/share/codermantle"

    @property
    def versions(self):
        return self.data / "versions"

    @property
    def state(self):
        return self.home / ".local/state/codermantle"

    @property
    def db(self):
        return self.state / "managed.json"

    @property
    def pending(self):
        return self.state / "pending.json"

    @property
    def marketplace(self):
        return self.config / "marketplace/.claude-plugin/marketplace.json"

    def alias(self, key: str) -> Path:
        return self.data / NAMES[key]

    def tree(self, key: str, record: dict) -> Path:
        tag, commit = record["tag"], record["commit"]
        if (
            key not in NAMES
            or not re.fullmatch(r"v[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", tag)
            or not re.fullmatch("[0-9a-f]{40}", commit)
        ):
            raise ValueError("Invalid checkout reference")
        return self.owned(self.versions / key / f"{tag}-{commit[:12]}", leaf=True)

    def owned(self, path: Path, *, leaf=False) -> Path:
        """A final link may itself be a target. Never follow a redirected parent."""
        if path == self.home or not path.is_relative_to(self.home) or ".." in path.parts:
            raise ValueError(f"Path outside home: {path}")
        anchor = path if leaf else path.parent
        if anchor.resolve() != anchor or (leaf and path.is_symlink()):
            raise ValueError(f"Refusing redirected path: {path}")
        return path

    def check(self):
        for path in (self.data, self.config, self.state, self.db, self.pending, self.versions):
            self.owned(path, leaf=True)
        for var, rel in (
            ("CODEX_HOME", ".codex"),
            ("CLAUDE_CONFIG_DIR", ".claude"),
            ("PI_CODING_AGENT_DIR", ".pi/agent"),
            ("XDG_CONFIG_HOME", ".config"),
        ):
            if (
                os.environ.get(var)
                and Path(os.environ[var]).expanduser().resolve() != self.home / rel
            ):
                raise ValueError(f"Non-default {var} is unsupported. No changes made.")
        for rel in (
            ".local/state/agent-workflow/managed.json",
            ".config/agent-workflow/AGENTS.md",
            ".local/bin/agent-skills",
        ):
            if os.path.lexists(self.home / rel):
                raise ValueError(
                    "Existing agent-skills deployment detected. Use a separate account or an isolated home."
                )
        for rel in (
            ".agents/skills",
            ".claude/skills",
            ".pi/agent/skills",
            ".codex/skills",
            ".claude/commands",
            ".codex/AGENTS.md",
            ".claude/CLAUDE.md",
            ".codex/config.toml",
            ".claude/settings.json",
        ):
            self.owned(self.home / rel, leaf=True)

        for rel in (".codex/AGENTS.md", ".claude/CLAUDE.md"):
            path = self.home / rel
            if path.is_file() and b".config/agent-workflow/AGENTS.md" in path.read_bytes():
                raise ValueError(f"An existing agent-skills workflow is referenced by {path}")


def managed_path(layout, rel):
    path = layout.owned(layout.home / rel)
    if str(path.relative_to(layout.home)) != rel:
        raise ValueError("Noncanonical state path")
    allowed = (
        layout.config,
        layout.data,
        layout.home / ".agents/skills",
        layout.home / ".claude/skills",
        layout.home / ".codex/plugins/cache/episodic-memory-dev/episodic-memory/1.6.0",
        layout.home / ".claude/plugins/cache/codermantle-memory/episodic-memory/1.6.0",
    )
    if not any(root in path.parents for root in allowed) and rel not in (
        ".codex/AGENTS.md",
        ".claude/CLAUDE.md",
        ".pi/agent/AGENTS.md",
        ".pi/agent/extensions/episodic-memory.ts",
        ".claude/settings.json",
        ".codex/.env",
    ):
        raise ValueError(f"Unrecognized managed path {path}")
    return path
