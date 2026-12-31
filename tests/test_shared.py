"""CLI regression tests. No client processes, network, or real user files."""

import json
from unittest.mock import patch

from codermantle import manager, memory, releases
from codermantle.memory import native
from test_lifecycle import LifecycleFixture


SKIP = "EPISODIC_MEMORY_SKIP_SUMMARIES"
SEARCH = "mcp__plugin_episodic-memory_episodic-memory__search"
READ = "mcp__plugin_episodic-memory_episodic-memory__read"


class SharedTests(LifecycleFixture):
    def setUp(self):
        super().setUp()
        self.file = self.home / ".claude/settings.json"
        self.file.parent.mkdir()
        self.md = self.home / ".claude/CLAUDE.md"
        self.env = self.home / ".codex/.env"
        self.cfg = {
            "enabledPlugins": {"episodic-memory@codermantle-memory": True},
            "permissions": {"allow": ["example", SEARCH]},
            "hooks": {"UserPromptSubmit": [{"hooks": [{"command": "editor-old", "async": True}]}]},
        }
        self.file.write_text(json.dumps(self.cfg))
        # Replace the native runtime and client probes. Keep the real settings planner,
        # state, switches, CLI checks and file transactions.
        self.enterContext(
            patch.object(native, "hosts", return_value=(self.home / "c", self.home / "a"))
        )
        self.enterContext(
            patch.object(
                memory,
                "targets",
                side_effect=lambda layout, tree, rec, grant: native.settings(layout.home, grant),
            )
        )
        self.enterContext(patch.object(memory, "audit"))

    def install(self):
        self.cli("init", "--memory", "--grant-read", "--apply")

    def editor(self):
        cfg = json.loads(self.file.read_bytes())
        cfg["hooks"] = {"UserPromptSubmit": [{"hooks": [{"command": "editor-new"}]}]}
        cfg["enabledPlugins"]["other@sample"] = True
        cfg["env"]["OTHER"] = "keep"
        cfg["permissions"]["allow"].insert(0, "other")
        cfg["permissions"]["deny"] = ["other-action"]
        self.file.write_text(json.dumps(cfg, sort_keys=True, indent=4))
        return cfg

    def update(self):
        record = {"tag": "v7.2.0", "commit": "a" * 40}
        with (
            patch.object(releases, "candidate", return_value="v7.2.0"),
            patch.object(releases, "resolve", return_value=record),
            patch("sys.stdin.isatty", return_value=True),
            patch("builtins.input", return_value="y"),
        ):
            self.cli("update", "superpowers")
        self.assertEqual(manager.read_state(self.layout)["current"]["superpowers"], record)

    def test_editor_upgrade_survives_doctor_update_rollback_and_uninstall(self):
        self.install()
        expected = self.editor()
        raw = self.file.read_bytes()
        self.cli("doctor")
        self.cli("manual")
        self.cli("sync")
        self.update()
        self.assertEqual(self.file.read_bytes(), raw)
        self.cli("rollback", "--apply")
        self.assertIn("v7.1.0", self.cli("status").splitlines()[0])
        self.assertEqual(self.file.read_bytes(), raw)
        self.cli("uninstall", "--apply")
        del expected["env"][SKIP]
        expected["permissions"]["allow"] = ["other", "example", SEARCH]
        self.assertEqual(json.loads(self.file.read_bytes()), expected)

    def test_existing_settings_are_not_claimed(self):
        self.cfg["env"] = {SKIP: "1"}
        self.cfg["permissions"]["allow"].append(READ)
        self.file.write_bytes(json.dumps(self.cfg, indent=2).replace("\n", "\r\n").encode())
        self.env.write_text(SKIP + "=1\n")
        self.install()
        self.editor()
        self.env.write_text(SKIP + "=1\nLOCAL=yes\n")
        before = self.file.read_bytes(), self.env.read_bytes()
        self.cli("doctor")
        self.cli("rollback", "--apply")
        self.cli("uninstall", "--apply")
        self.assertEqual((self.file.read_bytes(), self.env.read_bytes()), before)

    def test_env_coexists_with_comments_and_unrelated_keys(self):
        self.env.write_bytes(b"MY_EPISODIC_MEMORY_SKIP_SUMMARIES=unrelated\r\n# comment\r\n")
        self.install()
        self.env.write_bytes(b"A=1\n" + self.env.read_bytes() + b"B=2\n")
        before = self.env.read_bytes()
        self.cli("doctor")
        self.update()
        self.cli("rollback", "--apply")
        self.assertEqual(self.env.read_bytes(), before)
        self.cli("uninstall", "--apply")
        self.assertEqual(
            self.env.read_bytes(),
            b"A=1\nMY_EPISODIC_MEMORY_SKIP_SUMMARIES=unrelated\r\n# comment\r\nB=2\n",
        )

    def test_markdown_preserves_edits_on_both_sides_and_new_files(self):
        self.cli("init", "--apply")
        self.log.write_bytes(b"custom\n" + self.log.read_bytes() + b"trailing\n")
        self.md.write_bytes(b"personal\n" + self.md.read_bytes() + b"third party\n")
        before = self.log.read_bytes(), self.md.read_bytes()
        self.cli("doctor")
        self.update()
        self.cli("rollback", "--apply")
        self.assertEqual((self.log.read_bytes(), self.md.read_bytes()), before)
        self.cli("uninstall", "--apply")
        self.assertEqual(self.log.read_bytes(), b"custom\npersonal\ntrailing\n")
        self.assertEqual(self.md.read_bytes(), b"personal\nthird party\n")

    def test_drift_in_owned_fields_still_stops_operations(self):
        self.install()
        data = self.layout.db.read_bytes()
        orig = json.loads(self.file.read_bytes())
        for change in (
            {"env": {SKIP: "0"}},
            {"env": {}},
            {"permissions": {"allow": [SEARCH]}},
            {"permissions": {"allow": [READ]}},
        ):
            with self.subTest(change=change):
                new = json.dumps({**orig, **change}).encode()
                self.file.write_bytes(new)
                self.cli("doctor", expect=1)
                self.cli("rollback", "--apply", expect=1)
                self.cli("uninstall", "--apply", expect=1)
                self.assertEqual(self.layout.db.read_bytes(), data)
                self.assertEqual(self.file.read_bytes(), new)

    def test_unrequested_read_grants_remain_external(self):
        self.cli("init", "--memory", "--apply")
        cfg = json.loads(self.file.read_bytes())
        cfg["permissions"]["allow"] = [READ]
        self.file.write_text(json.dumps(cfg))
        self.cli("doctor")
        self.cli("uninstall", "--apply")
        del cfg["env"]
        self.assertEqual(json.loads(self.file.read_bytes()), cfg)

    def test_drift_in_env_or_block_is_not_repaired_by_switch(self):
        self.install()
        for path in (self.env, self.log, self.md):
            raw = path.read_bytes()
            for broken in (b"external only", raw + raw):
                with self.subTest(path=path, broken=broken):
                    path.write_bytes(broken)
                    self.cli("doctor", expect=1)
                    self.cli("rollback", "--apply", expect=1)
                    self.cli("uninstall", "--apply", expect=1)
                    self.assertEqual(path.read_bytes(), broken)
            path.write_bytes(raw)

    def test_concurrent_change_after_uninstall_plan_is_preserved(self):
        self.install()
        self.editor()
        data = self.layout.db.read_bytes()
        before = self.file.read_bytes()

        def race(*args, **kwargs):
            self.file.write_bytes(before + b" ")
            return original(*args, **kwargs)

        original = manager.change
        with patch.object(manager, "change", side_effect=race):
            self.cli("uninstall", "--apply", expect=1)
        self.assertEqual(self.file.read_bytes(), before + b" ")
        self.assertEqual(self.layout.db.read_bytes(), data)

    def test_duplicate_json_keys_are_never_silently_collapsed(self):
        broken = b'{"hooks":{"one":1},"hooks":{"two":2}}'
        self.file.write_bytes(broken)
        self.cli("init", "--memory", "--apply", expect=1)
        self.assertEqual(self.file.read_bytes(), broken)
        self.assertFalse(self.layout.db.exists())

    def test_uninstall_leaves_grants_and_empty_containers_that_predate_install(self):
        self.cfg.update({"env": {}, "permissions": {"allow": []}})
        self.file.write_text(json.dumps(self.cfg))
        self.install()
        cfg = json.loads(self.file.read_bytes())
        cfg["hooks"] = {}
        self.file.write_text(json.dumps(cfg))
        self.cli("uninstall", "--apply")
        self.assertEqual(json.loads(self.file.read_bytes()), {**self.cfg, "hooks": {}})

    def test_uninstall_keeps_later_env_lines_when_file_started_missing(self):
        self.install()
        self.env.write_bytes(self.env.read_bytes() + b"EXTRA=keep\n")
        self.cli("uninstall", "--apply")
        self.assertEqual(self.env.read_bytes(), b"EXTRA=keep\n")

    def test_same_file_changed_during_version_switch_aborts_without_clobbering(self):
        self.install()
        data = self.layout.db.read_bytes()
        original = manager.change

        def race(*args, **kwargs):
            self.editor()
            return original(*args, **kwargs)

        with patch.object(manager, "change", side_effect=race):
            self.cli("rollback", "--apply", expect=1)
        self.assertIn("editor-new", self.file.read_text())
        self.assertEqual(self.layout.db.read_bytes(), data)
        self.assertFalse(self.layout.pending.exists())
        self.cli("doctor")

    def test_multiline_value_cannot_impersonate_summary_assignment(self):
        self.install()
        raw = b'EXAMPLE="text\nEPISODIC_MEMORY_SKIP_SUMMARIES=1\nmore text"\n'
        self.env.write_bytes(raw)
        self.cli("doctor", expect=1)
        self.cli("uninstall", "--apply", expect=1)
        self.assertEqual(self.env.read_bytes(), raw)

    def test_mixed_line_endings_and_nonterminated_personal_rules(self):
        self.log.write_bytes(b"no newline")
        self.cli("init", "--apply")
        self.log.write_bytes(self.log.read_bytes().replace(b"\n", b"\r\n") + b"external\r\n")
        self.cli("doctor")
        self.cli("uninstall", "--apply")
        self.assertEqual(self.log.read_bytes(), b"no newline\r\nexternal\r\n")

    def test_removed_summary_permission_has_actionable_diagnostic(self):
        self.install()
        cfg = json.loads(self.file.read_bytes())
        cfg["permissions"]["allow"].remove(READ)
        self.file.write_text(json.dumps(cfg))
        self.assertIn("permissions.allow", self.cli("doctor", expect=1))
        del cfg["env"][SKIP]
        self.file.write_text(json.dumps(cfg))
        self.assertIn(SKIP, self.cli("doctor", expect=1))

    def test_env_multiline_bom_or_dotted_key_cannot_hide_missing_flag(self):
        self.install()
        for prefix in (b"\xef\xbb\xbfOTHER", b"OTHER.KEY", b"OTHER-NAME"):
            with self.subTest(prefix=prefix):
                raw = prefix + b'="A\nEPISODIC_MEMORY_SKIP_SUMMARIES=1\nB"\n'
                self.env.write_bytes(raw)
                self.cli("doctor", expect=1)
                self.cli("uninstall", "--apply", expect=1)
                self.assertEqual(self.env.read_bytes(), raw)

    def test_bom_conflict_is_not_followed_by_second_assignment(self):
        raw = b"\xef\xbb\xbfEPISODIC_MEMORY_SKIP_SUMMARIES=0\n"
        self.env.write_bytes(raw)
        self.cli("init", "--memory", "--apply", expect=1)
        self.assertEqual(self.env.read_bytes(), raw)

    def test_uninstall_never_changes_unrepresentable_json_numbers(self):
        self.install()
        text = json.dumps(json.loads(self.file.read_bytes()))
        for number in ("1e400", "NaN", "-Infinity", "1.0000000000000000001"):
            with self.subTest(number=number):
                raw = (text[:-1] + ', "other": ' + number + "}").encode()
                self.file.write_bytes(raw)
                self.cli("uninstall", "--apply", expect=1)
                self.assertEqual(self.file.read_bytes(), raw)
                self.assertTrue(self.layout.db.is_file())

    def test_uninstall_preserves_external_bom_when_removing_first_line(self):
        self.install()
        self.env.write_bytes(b"\xef\xbb\xbf" + self.env.read_bytes() + b"EXTERNAL=1\n")
        self.cli("uninstall", "--apply")
        self.assertEqual(self.env.read_bytes(), b"\xef\xbb\xbfEXTERNAL=1\n")
