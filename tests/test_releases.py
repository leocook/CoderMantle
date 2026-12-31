import datetime as dt
import os
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from codermantle import releases
from codermantle.paths import Layout


class ReleaseTests(TestCase):
    def test_stable_window_and_explicit_release(self):
        now = dt.datetime(2026, 3, 12, 12, tzinfo=dt.timezone.utc)
        rows = []
        for version, days in [
            ("v1.0.0", 10),
            ("v2.0.0", 7),
            ("v3.0.0", 6),
            ("v4.0.0", 14),
            ("v5.0.0", 14),
            ("nightly", 11),
        ]:
            rows.append(
                dict(
                    tag_name=version,
                    draft=version == "v4.0.0",
                    prerelease=version == "v5.0.0",
                    published_at=(now - dt.timedelta(days=days)).isoformat(),
                )
            )
        self.assertEqual(releases.pick(rows, now=now), "v2.0.0")
        self.assertEqual(releases.pick(rows, now=now, requested="3.0.0"), "v3.0.0")
        with self.assertRaises(ValueError):
            releases.pick(rows, requested="4.0.0")

    def test_unsafe_refs_rejected(self):
        for ref in ["../x", "v5", "v1.0.0/../../x", "v1..1", "v2.0.0-preview"]:
            with self.assertRaises(ValueError):
                releases.version(ref)

    def test_local_source_checked_against_commit(self):
        with (
            TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}),
        ):
            base = Path(tmp).resolve()
            layout = Layout(base / "home")
            layout.home.mkdir()
            src = base / "repo"

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "core.hooksPath=/dev/null", "-C", src, *args],
                    text=True,
                    stderr=subprocess.PIPE,
                ).strip()

            src.mkdir()
            git("init", "--template=")
            (src / "README").write_text("dummy")
            git("add", ".")
            git(
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-m",
                "fixture",
            )
            git("tag", "v1.0.0")
            record = {"tag": "v1.0.0", "commit": git("rev-parse", "HEAD")}
            cached = base / "cache/matt" / layout.tree("matt", record).name
            cached.parent.mkdir(parents=True)
            src.rename(cached)
            releases.ensure(layout, "matt", record, base / "cache")
            target = layout.tree("matt", record)
            self.assertEqual((target / "README").read_text(), "dummy")
            (target / "README").write_text("changed")
            with self.assertRaises(ValueError):
                releases.ensure(layout, "matt", record, base / "cache")
            bad = {**record, "commit": "0" * 40}
            cached.rename(cached.with_name(layout.tree("matt", bad).name))
            with self.assertRaises(ValueError):
                releases.ensure(layout, "matt", bad, base / "cache")
            self.assertFalse(layout.tree("matt", bad).exists())

    def test_memory_cache_is_reprobed_before_use(self):
        from codermantle import memory
        from codermantle.transactions import wire

        with TemporaryDirectory() as tmp:
            layout = Layout(Path(tmp).resolve())
            rec = releases.pinned("memory")
            cached = layout.tree("memory", rec)
            cached.mkdir(parents=True)
            (cached / ".runtime.json").write_bytes(wire({**rec, "digest": "demo"}))
            with (
                patch.object(releases, "verify"),
                patch.object(memory.runtime, "validate"),
                patch.object(memory.runtime, "seal", return_value="demo"),
                patch.object(memory.runtime, "probe", side_effect=ValueError("incompatible ABI")),
            ):
                with self.assertRaisesRegex(ValueError, "incompatible ABI"):
                    releases.ensure(layout, "memory", rec)
