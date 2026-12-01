# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class RendererTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.private = self.root / "private"
        self.private.mkdir(mode=0o700)
        self.script = Path(__file__).with_name("render-apisix.py")
        self.write("alice.key", "a" * 64)
        self.write("bob.key", "b" * 64)

    def write(self, name, value):
        path = self.private / name
        path.write_text(value)
        path.chmod(0o600)

    def render(self, users):
        self.write("consumers.json", json.dumps(users))
        return subprocess.run(
            [sys.executable, self.script, "--private", self.private, "--output-directory", self.root / "rendered"],
            text=True, capture_output=True, check=False, umask=0o077,
        )

    def test_idempotent_sorted_and_revocable(self):
        first = self.render(["bob", "alice"])
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, self.render(["alice", "bob"]).stdout)
        snapshot = Path(first.stdout.strip())
        self.assertEqual(snapshot.stat().st_mode & 0o777, 0o444)
        self.assertEqual(snapshot.parent.stat().st_mode & 0o777, 0o700)
        content = snapshot.read_text()
        self.assertTrue(content.endswith("#END\n"))
        self.assertIn("clincalc-bob", content)
        self.assertNotIn("clincalc-bob", Path(self.render(["alice"]).stdout.strip()).read_text())
        self.assertNotIn("clincalc-testbed", Path(self.render([]).stdout.strip()).read_text())

    def test_invalid_input_does_not_render_or_print_keys(self):
        for invalid in ["alice", ["../alice"], ["alice", "alice"], ["nobody"]]:
            self.assertNotEqual(self.render(invalid).returncode, 0)
        self.write("bob.key", "a" * 64)
        rejected = self.render(["alice", "bob"])
        self.assertNotEqual(rejected.returncode, 0)
        self.assertNotIn("a" * 64, rejected.stderr)
        self.assertFalse((self.root / "rendered").exists())

    def test_rejects_public_and_symlinked_key_files(self):
        key = self.private / "alice.key"
        key.chmod(0o644)
        self.assertNotEqual(self.render(["alice"]).returncode, 0)
        key.unlink()
        key.symlink_to(self.private / "bob.key")
        self.assertNotEqual(self.render(["alice"]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
