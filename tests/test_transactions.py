"""All file operations are on generated fixtures in separate temporary homes."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from codermantle.paths import Layout, Tree
from codermantle.transactions import change, recover, fingerprint


class TransactionTests(TestCase):
    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.base = Path(td.name).resolve()
        self.home = self.base / "Demo user"
        self.home.mkdir()
        self.layout = Layout(self.home)
        self.file = self.home / ".codex/AGENTS.md"
        self.file.parent.mkdir()
        self.file.write_bytes(b"original")
        self.other = self.home / ".claude/CLAUDE.md"

    def test_commit_and_backup(self):
        change(self.layout, "test", {self.file: b"after", self.other: self.file}, lambda: None)
        self.assertEqual(self.other.read_bytes(), b"after")
        self.assertTrue(self.other.is_symlink())
        self.assertEqual(
            (self.layout.state / "transactions/test/before/0").read_bytes(), b"original"
        )
        self.assertFalse(self.layout.pending.exists())

    def test_validation_failure_is_reversible(self):
        def reject():
            raise ValueError("simulated")

        with self.assertRaisesRegex(ValueError, "simulated"):
            change(self.layout, "trial", {self.file: b"new", self.other: b"new"}, reject)
        self.assertEqual(self.file.read_bytes(), b"original")
        self.assertFalse(self.other.exists())

    def test_interrupt_and_external_edit(self):
        def fail():
            raise OSError("verify")

        with patch("codermantle.transactions.recover", side_effect=OSError("power cut")):
            with self.assertRaises(OSError):
                change(self.layout, "stop", {self.file: b"new"}, fail)
        self.assertTrue(self.layout.pending.exists())
        self.file.write_bytes(b"unrelated")
        with self.assertRaises(ValueError):
            recover(self.layout)
        self.assertEqual(self.file.read_bytes(), b"unrelated")
        self.file.write_bytes(b"new")
        recover(self.layout)
        self.assertEqual(self.file.read_bytes(), b"original")

    def test_symlink_ancestor(self):
        self.other.parent.symlink_to(self.base)
        with self.assertRaises(ValueError):
            change(self.layout, "test", {self.other: b"outside"}, lambda: None)
        self.assertFalse((self.base / self.other.name).exists())

    def test_directory_rollback(self):
        source = self.base / "source"
        source.mkdir()
        (source / "index").write_bytes(b"x")
        target = self.layout.data / "tree"
        target.mkdir(parents=True)
        (target / "custom").write_bytes(b"original")
        initial = fingerprint(target)
        with self.assertRaisesRegex(ValueError, "stop"):
            change(
                self.layout,
                "dir",
                {target: Tree(source)},
                lambda: (_ for _ in ()).throw(ValueError("stop")),
            )
        self.assertEqual(fingerprint(target), initial)

    def test_journal_cannot_redirect_recovery(self):
        import json

        with patch("codermantle.transactions.recover", side_effect=OSError("power cut")):
            with self.assertRaises(OSError):
                change(
                    self.layout,
                    "stop",
                    {self.file: b"new"},
                    lambda: (_ for _ in ()).throw(ValueError("abort")),
                )
        another = self.home / "private"
        another.write_bytes(b"new")
        doc = json.loads(self.layout.pending.read_bytes())
        doc["changes"][0]["path"] = "private"
        self.layout.pending.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            recover(self.layout)
        self.assertEqual(another.read_bytes(), b"new")

    def test_external_writer_recreates_file_while_original_is_detached(self):
        rename = Path.rename

        def interleave(src, dst):
            moved = rename(src, dst)
            if src == self.file and dst.parent.name == "before":
                self.file.write_bytes(b"external")
            return moved

        with patch.object(Path, "rename", interleave), self.assertRaises((OSError, ValueError)):
            change(self.layout, "race", {self.file: b"new"}, lambda: None)
        self.assertEqual(self.file.read_bytes(), b"external")
        self.assertEqual(
            (self.layout.state / "transactions/race/before/0").read_bytes(), b"original"
        )
        self.assertTrue(self.layout.pending.exists())

    def test_recovery_cannot_overwrite_a_new_external_file(self):
        rename = Path.rename

        def interleave(src, dst):
            moved = rename(src, dst)
            if src == self.file and dst.parent.name == "cancelled":
                self.file.write_bytes(b"external")
            return moved

        def reject():
            raise ValueError("abort")

        with patch.object(Path, "rename", interleave), self.assertRaises((ValueError, OSError)):
            change(self.layout, "recover-race", {self.file: b"new"}, reject)
        self.assertEqual(self.file.read_bytes(), b"external")
        self.assertTrue(self.layout.pending.exists())

    def test_external_edit_between_final_check_and_detach_wins(self):
        rename = Path.rename

        def interleave(src, dst):
            if src == self.file and dst.parent.name == "before":
                self.file.write_bytes(b"external")
            return rename(src, dst)

        with patch.object(Path, "rename", interleave), self.assertRaises((OSError, ValueError)):
            change(self.layout, "late", {self.file: b"new"}, lambda: None)
        self.assertEqual(self.file.read_bytes(), b"external")

    def test_user_file_replacing_a_link_during_detach_stays_visible(self):
        self.other.parent.mkdir()
        self.other.symlink_to(self.file)
        rename = Path.rename

        def interleave(src, dst):
            if src == self.other and dst.parent.name == "before":
                self.other.unlink()
                self.other.write_bytes(b"my own instructions")
            return rename(src, dst)

        with patch.object(Path, "rename", interleave), self.assertRaises((OSError, ValueError)):
            change(self.layout, "late-link", {self.other: None}, lambda: None)
        self.assertEqual(self.other.read_bytes(), b"my own instructions")
