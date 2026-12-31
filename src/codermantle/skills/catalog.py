"""Read the two supported upstream catalogs without executing repository code."""

import json
import re
from pathlib import Path

PLUGINS = {"matt": "mattpocock-skills", "superpowers": "superpowers"}
REQUIRED = {
    "matt": {"grilling", "grill-me", "diagnosing-bugs", "tdd", "code-review"},
    "superpowers": {
        "brainstorming",
        "writing-plans",
        "executing-plans",
        "systematic-debugging",
        "test-driven-development",
        "using-superpowers",
        "verification-before-completion",
    },
}

# An offline preview can list the exact entry names for the first install.
# Updates derive the full list from the selected revision instead.
_PINNED_MATT = """
ask-matt code-review codebase-design diagnosing-bugs domain-modeling
grill-me grill-with-docs grilling handoff implement implement-spec
improve-codebase-architecture pr prototype research retro setup-matt-pocock-skills
tdd teach to-questionnaire to-spec to-tickets triage wait-what wayfinder wizard
writing-for-agents
"""
_PINNED_SUPERPOWERS = """
brainstorming diagnosing-superpowers dispatching-parallel-agents executing-plans
finishing-a-development-branch receiving-code-review requesting-code-review
subagent-driven-development systematic-debugging test-driven-development
using-git-worktrees using-superpowers verification-before-completion writing-plans
writing-skills
"""


def expected_names() -> set[str]:
    return {"superpowers", *_PINNED_SUPERPOWERS.split(), *_PINNED_MATT.split()}


def _field(text: str, key: str, default: str = "") -> str:
    """Read one scalar from the supported, deliberately narrow metadata format."""
    values = re.findall(rf"^[ \t]*{re.escape(key)}:[ \t]*(.*)$", text, re.MULTILINE)
    if len(values) > 1:
        raise ValueError(f"Duplicate skill metadata field: {key}")
    return values[0].strip() if values else default


def _validate_skill(folder: Path, key: str) -> None:
    name = folder.name
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", name):
        raise ValueError(f"Unsupported skill name: {name}")
    if folder.resolve() != folder or any(p.is_symlink() for p in folder.rglob("*")):
        raise ValueError(f"Linked skill paths are unsupported: {folder}")
    skill = folder / "SKILL.md"
    if not skill.is_file():
        raise ValueError(f"Missing upstream skill: {skill}")
    raw = skill.read_text(encoding="utf-8")
    header = re.match(r"\A---\n(.*?)^---[ \t]*$", raw, re.MULTILINE | re.DOTALL)
    if not header or _field(header[1], "name") != name:
        raise ValueError(f"Unexpected skill metadata: {skill}")
    if key != "matt":
        return
    if (folder / ".claude-plugin").exists():
        raise ValueError(f"A skill cannot also be a plugin: {name}")
    policy = folder / "agents/openai.yaml"
    yaml = policy.read_text(encoding="utf-8") if policy.is_file() else ""
    manual = _field(header[1], "disable-model-invocation", "false")
    implicit = _field(yaml, "allow_implicit_invocation", "true")
    if (manual, implicit) not in {("true", "false"), ("false", "true")}:
        raise ValueError(f"Inconsistent invocation policy: {name}")
    if (name in {"grilling", "diagnosing-bugs"} and manual != "false") or (
        name == "grill-me" and manual != "true"
    ):
        raise ValueError(f"Routing policy changed for {name}")


def inspect_tree(key: str, tree: Path, record: dict) -> dict[str, str]:
    """Validate a checkout and map each public name to a relative path."""
    tree = tree.absolute()
    manifest = tree / ".claude-plugin/plugin.json"
    root = tree / "skills"
    if manifest.resolve() != manifest or root.resolve() != root:
        raise ValueError(f"Linked catalog paths are unsupported: {tree}")
    plugin = json.loads(manifest.read_text(encoding="utf-8"))
    if plugin["name"] != PLUGINS[key] or "v" + plugin["version"] != record["tag"]:
        raise ValueError(f"Unexpected plugin identity or version: {key}")
    if key == "matt":
        entries = plugin["skills"]
    else:
        entries = [str(p.parent.relative_to(tree)) for p in sorted(root.glob("*/SKILL.md"))]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 250:
        raise ValueError(f"Invalid skill list: {key}")
    skills = {}
    for item in entries:
        path = Path(item)
        if len(path.parts) < 2 or path.parts[0] != "skills" or ".." in path.parts:
            raise ValueError(f"Invalid skill path: {path}")
        if path.name in skills or path.name == "superpowers":
            raise ValueError(f"Duplicate or reserved skill name: {path.name}")
        _validate_skill(tree / path, key)
        skills[path.name] = str(path)
    missing = REQUIRED[key] - skills.keys()
    if missing:
        raise ValueError(f"{key} is missing required skills: {sorted(missing)}")
    return skills


def pinned_tables() -> dict[str, dict[str, str]]:
    """Offline entry names for checking collisions before fetching upstream sources."""
    return {
        k: {n: f"skills/{n}" for n in names.split()}
        for k, names in [("matt", _PINNED_MATT), ("superpowers", _PINNED_SUPERPOWERS)]
    }
