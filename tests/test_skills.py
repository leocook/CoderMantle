"""Hermetic skill routing, manifest and entrypoint checks."""

import json
import tempfile
import unittest
from pathlib import Path


from codermantle import skills
from codermantle.paths import Layout


def write(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


class SkillTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        home = self.root / "User directory"
        self.layout = Layout(home)
        self.tables = {
            "matt": {
                name: f"skills/dev/{name}"
                for name in ("grill-me", "grilling", "diagnosing-bugs", "tdd", "code-review")
            },
            "superpowers": {
                name: f"skills/{name}"
                for name in (
                    "brainstorming",
                    "writing-plans",
                    "executing-plans",
                    "systematic-debugging",
                    "using-superpowers",
                    "test-driven-development",
                    "verification-before-completion",
                )
            },
        }
        self.plugin = self.root / "matt" / ".claude-plugin/plugin.json"
        self.manifest = {
            "name": "mattpocock-skills",
            "version": "1.0.0",
            "skills": ["./" + entry for entry in self.tables["matt"].values()],
        }
        write(self.plugin, json.dumps(self.manifest))
        write(
            self.root / "superpowers/.claude-plugin/plugin.json",
            '{"name":"superpowers","version":"1.0.0"}',
        )
        for key, entries in self.tables.items():
            for name, relative in entries.items():
                folder = self.root / key / relative
                policy = ""
                if name == "grill-me":
                    policy = "disable-model-invocation: true\n"
                    write(
                        folder / "agents/openai.yaml",
                        "policy:\n  allow_implicit_invocation: false\n",
                    )
                write(folder / "SKILL.md", f"---\nname: {name}\n{policy}---\n")

    def inspect(self, key="matt"):
        return skills.inspect_tree(key, self.root / key, {"tag": "v1.0.0"})

    def test_valid_plugins_and_preview(self):
        for key, entries in self.tables.items():
            self.assertEqual(self.inspect(key), entries)
        tables = skills.pinned_tables()
        names = skills.expected_names()
        self.assertEqual(
            names, {"superpowers"} | tables["matt"].keys() | tables["superpowers"].keys()
        )
        self.assertEqual(len(skills.manual(tables).splitlines()), 16)
        self.assertEqual(len(names), 27 + 16)
        self.assertTrue({"superpowers", "grill-me", "diagnosing-superpowers"} <= names)

    def test_rejects_missing_diagnosis_skill_and_ambiguous_manifest(self):
        entries = self.manifest["skills"]
        for bad in [
            entries + [entries[0]],
            entries + ["./skills/../external"],
            [entry for entry in entries if not entry.endswith("/diagnosing-bugs")],
        ]:
            with self.subTest(bad=bad):
                write(self.plugin, json.dumps({**self.manifest, "skills": bad}))
                with self.assertRaises(ValueError):
                    self.inspect()

    def test_rejects_escaping_links_and_unmatched_invocation_policies(self):
        folder = self.root / "matt/skills/dev/grill-me"
        link = folder / "extras"
        link.symlink_to(self.root / "missing")
        with self.assertRaises(ValueError):
            self.inspect()
        link.unlink()
        (folder / "agents/openai.yaml").unlink()
        with self.assertRaises(ValueError):
            self.inspect()

    def test_rejects_missing_autoselection_and_invalid_names(self):
        folder = self.root / "matt/skills/dev/grilling"
        write(folder / "agents/openai.yaml", "policy:\n  allow_implicit_invocation: false\n")
        write(folder / "SKILL.md", "---\nname: grilling\ndisable-model-invocation: true\n---\n")
        with self.assertRaises(ValueError):
            self.inspect()
        write(self.root / "superpowers/skills/writing-plans/SKILL.md", "---\nname: writing\n---\n")
        with self.assertRaises(ValueError):
            self.inspect("superpowers")

    def test_plan_preserves_instructions_and_never_writes_to_home(self):
        h = self.layout.home
        codex = h / ".codex/AGENTS.md"
        claude = h / ".claude/CLAUDE.md"
        for path in (codex, claude):
            write(path, "My personal rules.\n")
        plan = skills.targets(self.layout, self.tables)
        for path in (codex, claude):
            self.assertTrue(plan[path].startswith(b"My personal rules.\n"))
            self.assertEqual(path.read_text(), "My personal rules.\n")
            self.assertIn(b"~/.config/codermantle/AGENTS.md", plan[path])
            path.write_bytes(plan[path])
        self.assertEqual(plan, skills.targets(self.layout, self.tables))
        self.assertFalse(self.layout.config.exists())
        self.assertFalse(self.layout.data.exists())
        self.assertEqual(plan[h / ".pi/agent/AGENTS.md"], self.layout.config / "AGENTS.md")
        self.assertIn(b"diagnosing-bugs", plan[self.layout.config / "AGENTS.md"])

    def test_rejects_malformed_instruction_blocks_and_instruction_symlinks(self):
        codex = self.layout.home / ".codex/AGENTS.md"
        write(codex, "<!-- codermantle:start -->\n")
        with self.assertRaises(ValueError):
            skills.targets(self.layout, self.tables)
        codex.unlink()
        codex.symlink_to(self.root / "outside")
        with self.assertRaises(ValueError):
            skills.targets(self.layout, self.tables)

    def test_manual_links_route_to_originals_but_only_on_explicit_invocation(self):
        plan = skills.targets(self.layout, self.tables)
        data = self.layout.data
        lines = skills.manual(self.tables).splitlines()
        self.assertEqual(len(lines), len(self.tables["superpowers"]) + 1)
        for target in ("writing-plans", "superpowers"):
            original = "using-superpowers" if target == "superpowers" else target
            folder = data / "manual" / target
            for parent in (".agents/skills", ".claude/skills"):
                root = self.layout.home / parent
                self.assertEqual(plan[root / target], folder)
                self.assertEqual(
                    plan[root / "grilling"], self.layout.alias("matt") / "skills/dev/grilling"
                )
            self.assertIn(b"disable-model-invocation: true", plan[folder / "SKILL.md"])
            self.assertIn(b"allow_implicit_invocation: false", plan[folder / "agents/openai.yaml"])
            uri = f"~/.local/share/codermantle/superpowers/skills/{original}/SKILL.md"
            self.assertIn(uri.encode(), plan[folder / "SKILL.md"])
            expected = [f"${target}", f"/{target}", f"/skill:{target}"]
            self.assertIn(expected, [line.split()[:3] for line in lines])

    def test_unmanaged_command_and_plugin_conflicts(self):
        home = self.layout.home
        for file, content in (
            (".pi/agent/skills/diagnosing-bugs", ""),
            (".claude/commands/writing-plans.md", ""),
            (".codex/config.toml", '[plugins."superpowers@market"]\nenabled = true\n'),
            (".claude/settings.json", '{"enabledPlugins":{"mattpocock-skills@local":true}}'),
        ):
            with self.subTest(file=file):
                path = home / file
                write(path, content)
                with self.assertRaises(ValueError):
                    skills.check_conflicts(self.layout, self.tables)
                path.unlink()
        write(home / ".codex/config.toml", '[plugins."superpowers@market"]\nenabled = false\n')
        skills.check_conflicts(self.layout, self.tables)

    def test_renamed_links_cannot_bypass_explicit_invocation(self):
        root = self.layout.home / ".claude/skills"
        root.mkdir(parents=True)
        for destination in (
            self.layout.versions / "superpowers/v1/skills/brainstorming",
            self.layout.alias("superpowers") / "skills/brainstorming",
        ):
            with self.subTest(destination=destination):
                link = root / destination.parts[-3]
                link.symlink_to(destination)
                with self.assertRaises(ValueError):
                    skills.check_conflicts(self.layout, self.tables)
                link.unlink()

    def test_cross_provider_names_cannot_shadow_an_entry(self):
        self.tables["matt"]["superpowers"] = "skills/dev/superpowers"
        with self.assertRaises(ValueError):
            skills.check_conflicts(self.layout, self.tables)
