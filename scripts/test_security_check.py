"""Synthetic repository tests for the offline policy command."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import security_check as policy


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workflow = self.root / policy.WORKFLOW
        self.workflow.parent.mkdir(parents=True)
        self.workflow.write_text("\n".join(policy.CI_LINES))
        self.client = self.root / policy.CLIENT
        self.client.parent.mkdir(parents=True)
        self.client.write_text("import anthropic\n")
        subprocess.run(["git", "init", "-q"], cwd=self.root, env=self.env, check=True)

    def scan(self, expected):
        subprocess.run(
            ["git", "add", "-f", "."], cwd=self.root, env=self.env, check=True
        )
        result = subprocess.run(
            [sys.executable, "-B", policy.__file__],
            cwd=self.root,
            env=self.env,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertNotIn("synthetic-private-content", result.stdout + result.stderr)
        return result.stderr

    def test_allowed_client_and_documentation(self):
        (self.root / "data").mkdir()
        (self.root / "data/README.md").touch()
        (self.client.parent / "other.py").write_text("# import anthropic\n")
        self.scan(0)

    def test_restricted_files_even_if_forced_into_git(self):
        for name in (
            "backend/uv.lock",
            "keyfile.json",
            "old.bundle",
            ".env.local",
            "data/private.db",
        ):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_text("synthetic-private-content")
        self.assertEqual(self.scan(1).count("Restricted tracked path"), 5)

    def test_direct_and_nested_imports(self):
        (self.client.parent / "other.py").write_text(
            "def f():\n    import anthropic as sdk"
        )
        (self.client.parent / "third.py").write_text(
            "from anthropic.types import Message"
        )
        self.assertEqual(self.scan(1).count("Direct Anthropic SDK import"), 2)

    def test_commented_out_audit(self):
        self.workflow.write_text(
            self.workflow.read_text().replace("run: npm audit", "# run: npm audit")
        )
        self.assertIn("Missing CI line: run: npm audit", self.scan(1))

    def test_bad_source_does_not_print_contents(self):
        self.client.write_text("synthetic-private-content = (")
        self.assertIn("Could not read or parse", self.scan(1))

    def test_symlink_is_rejected(self):
        self.client.unlink()
        self.client.symlink_to(self.workflow)
        self.assertIn("Expected regular file", self.scan(1))
