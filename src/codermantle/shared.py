"""Validate installed entries and undo only what this installation added."""

from codecs import BOM_UTF8
from pathlib import Path

from .memory import native
from .skills.entries import instruction_block, instructions

CLAUDE = ".claude/settings.json"
ENV = ".codex/.env"
FILES = {CLAUDE, ENV, ".codex/AGENTS.md", ".claude/CLAUDE.md"}


def checked(path: Path, rel: str, grant_read: bool) -> bytes:
    """An idempotent plan proves every required field or block is already present."""
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or redirected shared file: {path}")
    raw = path.read_bytes()
    if rel == CLAUDE:
        expected = native.claude_settings(raw, grant_read)
    elif rel == ENV:
        expected = native.codex_env(raw)
    else:
        expected = instructions(path, raw)
    if expected != raw:
        if rel == CLAUDE and native.SKIP in native.parse_settings(raw).get("env", {}):
            missing = "permissions.allow entries for Episodic Memory search and read"
        elif rel in (CLAUDE, ENV):
            missing = native.SKIP
        else:
            missing = "CoderMantle instruction block"
        raise ValueError(f"Missing {missing} in {path}")
    return raw


def _remove_settings(raw: bytes, original: bytes, grant_read: bool) -> bytes:
    cfg = native.parse_settings(raw)
    prior = native.parse_settings(original)
    if native.SKIP not in prior.get("env", {}):
        del cfg["env"][native.SKIP]
        if not cfg["env"] and "env" not in prior:
            del cfg["env"]
    if grant_read:
        permissions = cfg["permissions"]
        prior_permissions = prior.get("permissions", {})
        for name in native.PERMISSIONS:
            if name not in prior_permissions.get("allow", []):
                permissions["allow"].remove(name)
        if not permissions["allow"] and "allow" not in prior_permissions:
            del permissions["allow"]
        if not permissions and "permissions" not in prior:
            del cfg["permissions"]
    return native.encode_settings(raw, cfg)


def remove(
    path: Path, rel: str, raw: bytes, original: bytes | None, grant_read: bool
) -> bytes | None:
    """The caller validated raw and will check its full fingerprint again at commit."""
    if rel == CLAUDE:
        if original is None:
            raise ValueError("Missing original Claude Code settings")
        return _remove_settings(raw, original, grant_read)
    if rel == ENV:
        index = native.summary_line(raw)
        if index is None:
            raise ValueError("Missing Codex summary setting")
        lines = raw.splitlines(keepends=True)
        del lines[index]
        remaining = b"".join(lines)
        if index == 0 and raw.startswith(BOM_UTF8) and remaining:
            remaining = BOM_UTF8 + remaining
    else:
        prefix, _, suffix = raw.partition(instruction_block(path, raw))
        suffix = (
            suffix.removeprefix(b"\r\n")
            if suffix.startswith(b"\r\n")
            else suffix.removeprefix(b"\n")
        )
        for newline in (b"\r\n", b"\n"):
            if original and prefix.endswith(original + newline * 2):
                prefix = prefix[: -2 * len(newline)]
                if suffix and not prefix.endswith(b"\n") and not suffix.startswith((b"\n", b"\r")):
                    prefix += newline
                break
        remaining = prefix + suffix
    return remaining if remaining or original is not None else None
