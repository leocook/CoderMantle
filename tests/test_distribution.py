import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent


def scanner():
    spec = importlib.util.spec_from_file_location(
        "check_release", ROOT / "scripts/check_release.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


class ReleaseCheck(unittest.TestCase):
    def test_private_material_is_rejected(self):
        for name, value in [
            ("docs/a.md", b"notes " + b"/Us" + b"ers/" + b"example/"),
            ("docs/a.md", b"gh" + "p_".encode() + b"a" * 39),
            ("docs/a.md", b"secret=" + b"sk-" + b"a" * 44),
            ("docs/a.md", b"https://" + b"me:pass" + b"@example.invalid"),
            ("docs/export.jsonl", b"{}"),
            ("docs/.env", b""),
            ("../outside", b"ok"),
            ("src/codermantle/private/log.md", b"entry"),
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                scanner().inspect(name, value)

    def test_valid_document(self):
        scanner().inspect("docs/installation.md", b"Use ~/.config/codermantle for global rules.")
