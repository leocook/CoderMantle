"""Read-only validation of the two independently registered native plugins."""

from decimal import Decimal
import json
import math
import os
import re
from pathlib import Path
import subprocess
import sys
import tomllib

from .runtime import PARTS, PIN, SKIP, contract, require

CODEX = "episodic-memory@episodic-memory-dev"
CLAUDE = "episodic-memory@codermantle-memory"
OVERRIDES = {
    "EPISODIC_MEMORY_CONFIG_DIR",
    "EPISODIC_MEMORY_DB_PATH",
    "EPISODIC_MEMORY_DISABLE_AUTO_SYNC",
    "PERSONAL_SUPERPOWERS_DIR",
    "TEST_DB_PATH",
    "TEST_ARCHIVE_DIR",
}
PERMISSIONS = [
    "mcp__plugin_episodic-memory_episodic-memory__" + name for name in ("search", "read")
]


def _read(home: Path, rel: str) -> str:
    path = home / rel
    require(
        path.resolve() == path and path.is_file(),
        f"missing or unsafe {rel}; check plugin registration",
    )
    return path.read_bytes().decode()


def hosts(home: Path, tree: Path) -> tuple[Path, Path]:
    """Validate the native identity separately from the updatable runtime."""
    cfg = tomllib.loads(_read(home, ".codex/config.toml"))
    plugins = cfg.get("plugins", {})
    require(
        [k for k in plugins if k.startswith("episodic-memory@") and plugins[k].get("enabled")]
        == [CODEX]
        and cfg.get("marketplaces", {}).get("episodic-memory-dev", {}).get("ref") == PIN,
        "expected one enabled Codex plugin at the pinned commit",
    )
    codex = home / ".codex/plugins/cache/episodic-memory-dev/episodic-memory/1.6.0"
    claude = home / ".claude/plugins/cache/codermantle-memory/episodic-memory/1.6.0"
    for host in (codex, claude):
        require(host.resolve() == host and host.is_dir(), f"invalid plugin root {host}")
        require(contract(host) == contract(tree), "native registration, hooks or tools changed")
    # Codex checks out the pinned marketplace revision as a detached HEAD.
    require(
        _read(home, str(codex.relative_to(home) / ".git/HEAD")).strip() == PIN,
        "Codex cache is not the pinned checkout",
    )
    registry = json.loads(_read(home, ".claude/plugins/installed_plugins.json"))["plugins"]
    active = parse_settings(_read(home, ".claude/settings.json")).get("enabledPlugins", {})
    require(
        [k for k in registry if k.startswith("episodic-memory@")] == [CLAUDE]
        and len(registry[CLAUDE]) == 1
        and active.get(CLAUDE) is True,
        "expected a single enabled Claude Code registration",
    )
    entry = registry[CLAUDE][0]
    require(
        entry.get("scope") == "user"
        and entry.get("gitCommitSha") == PIN
        and entry.get("installPath") == str(claude),
        "Claude Code registration changed",
    )
    for folder in (*PARTS, "package.json", "package-lock.json"):
        require(not (codex / folder).is_symlink(), "unsupported linked Codex plugin contents")
    return codex, claude


def parse_settings(raw: str | bytes) -> dict:
    def unique(items):
        result = dict(items)
        require(len(items) == len(result), "duplicate key in Claude Code settings")
        return result

    cfg = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(cfg, dict), "expected a Claude Code settings object")
    return cfg


def encode_settings(raw: bytes, cfg: dict) -> bytes:
    # Re-encoding another tool's decimal as a rounded float would change its value.
    # Do this check only on a write, never on a component switch.
    def lossless(value):
        number = float(value)
        require(
            math.isfinite(number) and Decimal(str(number)) == Decimal(value),
            "cannot safely rewrite a number in Claude Code settings",
        )
        return number

    json.loads(raw, parse_float=lossless, parse_constant=lossless)
    return (json.dumps(cfg, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def claude_settings(raw: bytes, grant_read: bool) -> bytes:
    cfg = parse_settings(raw)
    env = cfg.setdefault("env", {})
    require(
        isinstance(env, dict) and env.get(SKIP, "1") == "1", f"conflicting Claude Code env.{SKIP}"
    )
    for key in OVERRIDES:
        require(key not in env, f"unexpected environment override {key}")
    changed = SKIP not in env
    env[SKIP] = "1"
    if grant_read:
        permissions = cfg.setdefault("permissions", {})
        require(isinstance(permissions, dict), "unexpected Claude Code permissions")
        allow = permissions.setdefault("allow", [])
        require(isinstance(allow, list), "unexpected Claude Code permission list")
        for name in PERMISSIONS:
            require(allow.count(name) <= 1, "duplicate Claude memory permission")
            if name not in allow:
                allow.append(name)
                changed = True
    return encode_settings(raw, cfg) if changed else raw


def summary_line(contents: bytes) -> int | None:
    """Locate one active setting. Ignore lookalikes in comments, other keys and quoted values."""
    found = None
    quote = None
    for i, line in enumerate(contents.splitlines()):
        text = line.decode("utf-8-sig" if i == 0 else "utf-8")
        if not quote:
            if not text.strip() or text.lstrip().startswith("#"):
                continue
            match = re.match(r"\s*(?:export\s+)?([a-zA-Z_][a-zA-Z_0-9.-]*)\s*(?:=|$)", text)
            require(match, f"ambiguous Codex .env assignment on line {i + 1}")
            key = match[1]
            require(key not in OVERRIDES, f"unexpected environment override {key}")
            if key == SKIP:
                require(found is None and text.strip() == SKIP + "=1", f"conflicting Codex {SKIP}")
                found = i
            value = text[match.end() :].lstrip()
            if not value.startswith(("'", '"')):
                continue
            quote, text = value[0], value[1:]
        if quote in re.findall(r"""\\.|['"]""", text):
            quote = None
    require(not quote, "unterminated quoted value in Codex .env")
    return found


def codex_env(contents: bytes) -> bytes:
    if summary_line(contents) is None:
        if contents and not contents.endswith(b"\n"):
            contents += b"\n"
        contents += (SKIP + "=1\n").encode()
    return contents


def settings(home: Path, grant_read: bool) -> dict[Path, bytes]:
    """Only the explicit permission option adds an allow entry. Preserve other keys."""
    raw = _read(home, ".claude/settings.json").encode()
    envfile = home / ".codex/.env"
    require(
        envfile.resolve() == envfile and (not envfile.exists() or envfile.is_file()),
        "unsafe Codex .env",
    )
    require(os.environ.get(SKIP, "1") == "1", "conflicting summary environment variable")
    for key in OVERRIDES:
        require(not os.getenv(key), f"unexpected environment override {key}")
    return {
        envfile: codex_env(envfile.read_bytes() if envfile.exists() else b""),
        home / ".claude/settings.json": claude_settings(raw, grant_read),
    }


def check_hook(home: Path):
    """Isolate blocking app-server I/O in a child. Never set hook trust."""
    result = subprocess.run(
        [sys.executable, "-I", Path(__file__).with_name("hook.py")],
        cwd=home,
        # A hooks/list request can trigger a marketplace refresh in app-server.
        # Only the diagnostic child needs to stay on the installed Git checkout.
        env={
            **os.environ,
            "HOME": str(home),
            "CODEX_HOME": str(home / ".codex"),
            "GIT_ALLOW_PROTOCOL": "",
        },
        text=True,
        capture_output=True,
        timeout=45,
    )
    status = result.stdout.strip()
    require(
        result.returncode == 0 and status == "trusted",
        f"review SessionStart in Codex /hooks ({status or 'unavailable'})",
    )
