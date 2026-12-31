"""Hermetic command tests with deterministic release catalogs and temporary HOME."""

import contextlib
import io
import os
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from codermantle.cli import main
from codermantle.paths import Layout
from codermantle import releases, skills


class LifecycleFixture(unittest.TestCase):
    def setUp(self):
        ctx = contextlib.ExitStack()
        self.addCleanup(ctx.close)
        ctx.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.home = Path(ctx.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.layout = Layout(self.home)
        self.log = self.home / ".codex/AGENTS.md"
        self.log.parent.mkdir()
        self.log.write_bytes(b"personal\n")
        self.skills = self.home / ".agents/skills"
        ctx.enter_context(
            patch.dict(os.environ, {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}, clear=True)
        )
        ctx.enter_context(patch("codermantle.manager.check_host"))
        ctx.enter_context(patch.object(releases, "verify"))

        def fetch(layout, key, rec, offline=None):
            root = layout.tree(key, rec)
            root.mkdir(parents=True, exist_ok=True)
            return root

        self.ensure = ctx.enter_context(patch.object(releases, "ensure", side_effect=fetch))

        def table(key, tree, record):
            tables = skills.pinned_tables()
            if record["tag"] == "v6.3.0":
                tables["superpowers"].pop("diagnosing-superpowers")
            for rel in tables[key].values():
                (tree / rel).mkdir(parents=True, exist_ok=True)
                (tree / rel / "SKILL.md").write_text("fixture")
            return tables[key]

        ctx.enter_context(patch.object(skills, "inspect_tree", side_effect=table))

    def cli(self, *args, expect=0):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            status = main(list(args))
        self.assertEqual(status, expect, buf.getvalue())
        return buf.getvalue()


class LifecycleTests(LifecycleFixture):
    def test_init_preview_never_downloads_or_writes(self):
        files = list(self.home.rglob("*"))
        for opts in ([], ["--dry-run"], ["--memory", "--dry-run"]):
            self.assertIn("Preview", self.cli("init", *opts))
        self.ensure.assert_not_called()
        self.assertEqual(list(self.home.rglob("*")), files)

    def test_legacy_is_not_adopted(self):
        prior = self.home / ".local/state/agent-workflow/managed.json"
        prior.parent.mkdir(parents=True)
        prior.write_bytes(b"private")
        self.assertIn("agent-skills", self.cli("init", "--apply", expect=1))
        self.ensure.assert_not_called()
        self.assertFalse(self.layout.state.exists())

    def test_collision_in_second_root_stops_everything(self):
        other = self.home / ".claude/skills/grilling"
        other.mkdir(parents=True)
        self.cli("init", "--apply", expect=1)
        self.ensure.assert_not_called()
        self.assertTrue(other.is_dir())
        self.assertFalse(self.skills.exists())

    def test_install_doctor_sync_rollback_uninstall(self):
        self.cli("init", "--apply")
        db = self.layout.db.read_bytes()
        self.assertNotIn("memory", json.loads(db)["current"])
        self.assertFalse((self.home / ".config/superpowers").exists())
        self.assertFalse((self.home / ".claude/settings.json").exists())
        self.cli("init", "--apply")
        self.assertEqual(db, self.layout.db.read_bytes())
        self.cli("init", "--memory", "--apply", expect=1)
        self.cli("doctor")
        self.assertEqual(len(list(self.skills.iterdir())), 43)
        self.assertEqual(self.cli("manual").count("/skill:"), 16)
        self.cli("sync", "memory", expect=1)
        (self.skills / "writing-plans").unlink()
        self.cli("doctor", expect=1)
        self.cli("sync")
        self.cli("doctor")
        self.cli("rollback")
        self.assertEqual(db, self.layout.db.read_bytes())
        self.cli("rollback", "--apply")
        self.assertIn("v6.3.0", self.cli("status"))
        self.assertFalse(os.path.lexists(self.skills / "diagnosing-superpowers"))
        self.cli("uninstall")
        self.assertTrue(self.layout.db.exists())
        self.cli("uninstall", "--apply")
        self.assertFalse(self.layout.db.exists())
        self.assertEqual(self.log.read_bytes(), b"personal\n")
        self.assertFalse(list(self.skills.iterdir()))

    def test_refuse_drift_preserve_customized_rules(self):
        self.cli("init", "--apply")
        entry = self.skills / "writing-plans"
        entry.unlink()
        entry.write_text("my file")
        self.cli("sync", expect=1)
        self.cli("uninstall", "--apply", expect=1)
        self.assertEqual(entry.read_text(), "my file")
        entry.unlink()
        self.cli("sync")
        rules = self.layout.config / "AGENTS.md"
        rules.write_text("custom")
        self.cli("uninstall", "--apply")
        self.assertEqual(rules.read_text(), "custom")

    def test_confirmation_and_failed_switch(self):
        self.cli("init", "--apply")
        prev = self.layout.db.read_bytes()
        record = {"tag": "v7.2.0", "commit": "1" * 40}
        with (
            patch.object(releases, "candidate", return_value="v7.2.0"),
            patch.object(releases, "resolve", return_value=record),
            patch("sys.stdin.isatty", return_value=True),
        ):
            with patch("builtins.input", return_value="n"):
                self.cli("update", "superpowers")
            self.assertEqual(prev, self.layout.db.read_bytes())
            with patch("builtins.input", return_value="y"):
                self.cli("update", "superpowers")
            self.assertEqual(
                json.loads(self.layout.db.read_bytes())["current"]["superpowers"], record
            )
            self.cli("rollback", "--apply")
            self.assertEqual(
                json.loads(prev)["current"], json.loads(self.layout.db.read_bytes())["current"]
            )

    def test_local_marketplace_is_opt_in(self):
        self.cli("memory", "marketplace")
        self.assertFalse(self.layout.marketplace.exists())
        self.cli("memory", "marketplace", "--apply")
        catalog = json.loads(self.layout.marketplace.read_bytes())
        self.assertEqual(catalog["plugins"][0]["source"]["sha"], releases.PIN["memory"]["commit"])
        self.assertFalse(self.layout.db.exists())

    def test_residual_workflow_is_detected(self):
        self.log.write_text("See ~/.config/agent-workflow/AGENTS.md")
        self.cli("init", "--apply", expect=1)
        self.ensure.assert_not_called()

    def test_uninstall_waits_for_active_memory_sync(self):
        from codermantle import manager

        state = {"current": {"memory": {}}, "files": {}}
        lock = self.home / ".config/superpowers/logs/episodic-memory-sync.lock"
        lock.parent.mkdir(parents=True)
        lock.touch()
        with self.assertRaisesRegex(ValueError, "sync"):
            manager.uninstall(self.layout, state, False)

    def test_initial_approval_does_not_override_a_racing_change(self):
        from codermantle import manager

        file = self.home / ".claude/settings.json"
        file.parent.mkdir()
        file.write_text("{}")
        snapshot = manager.preview(self.layout, True, False)
        self.assertIn(file, snapshot)
        self.assertIn(self.home / ".codex/.env", snapshot)

    def test_memory_rollback_keeps_new_skills_and_post_update_data(self):
        """Simulate a memory update followed by an unrelated skills update."""
        from codermantle import manager, memory

        version1 = releases.pinned("memory")
        version2 = {"tag": "v1.7.0", "commit": "3" * 40}
        old = {k: releases.pinned(k) for k in ["matt", "superpowers"]}
        old["memory"] = version1
        new = {**old, "memory": version2}
        last = {**new, "matt": {"tag": "v1.4.0", "commit": "4" * 40}}
        for record in [old, new, last]:
            for key, rec in record.items():
                self.ensure(self.layout, key, rec)
        self.layout.state.mkdir(parents=True)
        with patch.object(memory, "targets", return_value={}), patch.object(memory, "audit"):
            initial = manager.preview(self.layout, True, False)
            manager._switch(self.layout, None, last, [old, new], False, initial)
            data = self.home / ".config/superpowers/conversation-archive"
            data.mkdir(parents=True)
            saved = data / "after-upgrade"
            saved.write_bytes(b"new conversation")
            self.cli("rollback", "memory", "--apply")
            current = manager.read_state(self.layout)["current"]
            self.assertEqual(current, {**last, "memory": version1})
            self.assertEqual(saved.read_bytes(), b"new conversation")
            self.cli("rollback", "--apply")
            self.assertEqual(manager.read_state(self.layout)["current"], old)
            self.assertEqual(saved.read_bytes(), b"new conversation")

    def test_switch_verification_error_reverts_snapshot_and_entries(self):
        from codermantle import manager

        self.cli("init", "--apply")
        baseline = self.layout.db.read_bytes()
        old_alias = self.layout.alias("superpowers").readlink()
        with patch.object(manager, "audit", side_effect=ValueError("stop after switch")):
            with self.assertRaisesRegex(ValueError, "stop after switch"):
                manager.rollback(self.layout, manager.read_state(self.layout), None, True)
        self.assertEqual(self.layout.db.read_bytes(), baseline)
        self.assertEqual(self.layout.alias("superpowers").readlink(), old_alias)
        self.assertTrue((self.skills / "diagnosing-superpowers").is_symlink())
        self.cli("doctor")
