"""Exercise the public release check against actual Git objects, without a remote."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve().parents[3] / "scripts/check_public.py"


class PublicBoundaryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgSign", "false")
        self.git("config", "core.hooksPath", ".unused")

    def git(self, *args):
        return (
            subprocess.check_output(
                ["git", *args], cwd=self.root, env=self.env, stderr=subprocess.STDOUT
            )
            .decode()
            .strip()
        )

    def stage(self, path, content):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
        self.git("add", "-f", "--", path)
        return file

    def check(self, *args):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        return result.returncode, result.stdout + result.stderr

    def test_contracts_and_public_docs_are_allowed(self):
        self.stage("extensions/v1/manifest.schema.json", "{}")
        self.stage("README.md", "Separate ai-marketing-commercial repository")
        self.stage("package.json", '{"name":"ai-marketing-console"}')
        self.stage(".env.example", "FAKE_EXAMPLE=")
        self.stage("src/adapter.py", "from marketing_platform.extensions import protocol")
        code, messages = self.check()
        self.assertEqual(code, 0, messages)

    def test_guard_reads_index_instead_of_clean_working_copy(self):
        file = self.stage("src/adapter.py", "from marketing_commercial.api import client")
        file.write_text("pass", encoding="utf-8")
        code, messages = self.check()
        self.assertEqual(code, 1, messages)
        self.assertIn("src/adapter.py", messages)

    def test_private_paths_dependencies_and_keys_are_rejected_without_printing_content(self):
        paths = {
            "backend/src/Marketing_Commercial/code.py": "pass",
            "extensions/Commercial/readme.md": "do-not-log",
            "src/wrapper.py": "import importlib\nimportlib.import_module('marketing_commercial.api')",
            "backend/pyproject.toml": '[project]\ndependencies=["ai-marketing-commercial>=1"]',
            "requirements-dev.txt": "-e ../ai-marketing-commercial",
            ".env.production": "do-not-log",
            "backups/personal-v1/local.json": "do-not-log",
            "backup/pg_hba.conf": "do-not-log",
            "data/PG_VERSION": "do-not-log",
            "history/pgpass.conf": "do-not-log",
            "staged/copy.json": '{"scope":"marketing-local-v1","password":"do-not-log"}',
            "fixtures/old.KEY": "do-not-log",
            ".gitmodules": "do-not-log",
        }
        for path, source in paths.items():
            self.stage(path, source)
        code, messages = self.check()
        self.assertEqual(code, 1, messages)
        for path in paths:
            self.assertIn(path, messages)
        self.assertNotIn("do-not-log", messages)

    def test_a_nested_git_repo_cannot_be_committed_as_a_gitlink(self):
        self.stage("README.md", "readme")
        self.git("commit", "-qm", "setup")
        self.git(
            "update-index",
            "--add",
            "--cacheinfo",
            "160000",
            self.git("rev-parse", "HEAD"),
            "vendor",
        )
        code, messages = self.check()
        self.assertEqual(code, 1, messages)
        self.assertIn("vendor", messages)

    def test_renaming_a_marked_file_or_packaging_a_private_wheel_does_not_hide_it(self):
        self.stage("docs/notes.md", "<!-- repo-scope: " + "commercial-only -->")
        self.stage("src/shared.py", "# repo-scope: " + "commercial-only\npass")
        self.stage("vendor/ai_marketing_commercial-1.0-py3-none-any.whl", "placeholder")
        code, messages = self.check()
        self.assertEqual(code, 1, messages)
        for name in ("docs/notes.md", "src/shared.py", "vendor/ai_marketing_commercial"):
            self.assertIn(name, messages)

    def test_head_check_catches_committed_copy_even_if_index_is_fixed(self):
        self.stage("tool.py", "import marketing_commercial as hidden")
        self.git("commit", "-qm", "sample")
        self.stage("tool.py", "pass")
        self.assertEqual(self.check()[0], 0)
        code, messages = self.check("--head")
        self.assertEqual(code, 1, messages)
        self.assertIn("tool.py", messages)
