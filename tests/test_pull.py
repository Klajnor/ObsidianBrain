"""Настоящий Git на временных локальных репозиториях; без сети и ключей."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]


def _load_pull(vaults):
    """Загрузить pull.py с подменённым common.VAULTS: локальный .env не читается."""
    common = ModuleType("common")
    common.VAULTS = list(vaults)
    with patch.dict(sys.modules, {"common": common}):
        spec = importlib.util.spec_from_file_location("pull_under_test", PROJECT / "pull.py")
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
    return module


class PullTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.remote = self.root / "remote.git"
        self.git(self.root, "init", "--bare", str(self.remote))
        # HEAD по умолчанию указывает на main: клоны пустого remote не остаются на master.
        self.git(self.remote, "symbolic-ref", "HEAD", "refs/heads/main")
        self.other = self.root / "other"
        self.git(self.root, "clone", str(self.remote), str(self.other))
        (self.other / "seed.md").write_text("seed\n", encoding="utf-8")
        self.git(self.other, "add", "seed.md")
        self.git(self.other, "commit", "-m", "Seed")
        self.git(self.other, "push", "-u", "origin", "main")
        self.vault = self._clone("vault")

    def git(self, directory, *args):
        return subprocess.run(["git", "-C", str(directory), *args], check=True,
                              capture_output=True, encoding="utf-8", timeout=30).stdout.strip()

    def _clone(self, name) -> Path:
        path = self.root / name
        self.git(self.root, "clone", str(self.remote), str(path))
        return path

    def _push_from_other(self, name: str) -> None:
        (self.other / name).write_text("from origin\n", encoding="utf-8")
        self.git(self.other, "add", name)
        self.git(self.other, "commit", "-m", "Remote")
        self.git(self.other, "push")

    def _run_pull(self, vaults):
        module = _load_pull(vaults)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = module.main()
        return code, out.getvalue(), err.getvalue()

    def test_pulls_every_vault_with_upstream(self):
        second = self._clone("second")
        self._push_from_other("remote.md")
        code, out, err = self._run_pull([self.vault, second])
        self.assertEqual((code, err), (0, ""))
        for vault in (self.vault, second):
            self.assertEqual((vault / "remote.md").read_text(encoding="utf-8"), "from origin\n")
        self.assertIn("vault: ", out)
        self.assertIn("second: ", out)

    def test_failure_of_one_vault_does_not_block_others(self):
        orphan = self.root / "orphan"
        orphan.mkdir()
        self.git(orphan, "init")
        self.git(orphan, "remote", "add", "origin", str(self.remote))
        (orphan / "local.md").write_text("local\n", encoding="utf-8")
        self.git(orphan, "add", "local.md")
        self.git(orphan, "commit", "-m", "Local")
        self._push_from_other("remote.md")
        code, out, err = self._run_pull([orphan, self.vault])
        self.assertEqual(code, 1)
        self.assertEqual((self.vault / "remote.md").read_text(encoding="utf-8"), "from origin\n")
        self.assertIn("orphan: у ветки нет upstream", err)
        self.assertNotIn(str(self.root), err)
        self.assertNotIn("remote.git", err)
        self.assertNotIn("orphan: ", out)

    def test_directory_without_git_is_skipped(self):
        plain = self.root / "plain"
        plain.mkdir()
        self._push_from_other("remote.md")
        code, out, err = self._run_pull([plain, self.vault])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("plain: пропуск, не git-репозиторий", out)
        self.assertEqual((self.vault / "remote.md").read_text(encoding="utf-8"), "from origin\n")

    def test_git_unavailable_counts_as_failure(self):
        fake = self.root / "fake"
        (fake / ".git").mkdir(parents=True)
        module = _load_pull([fake])
        err = io.StringIO()
        with patch.object(module, "_run", side_effect=RuntimeError("Git недоступен")):
            with contextlib.redirect_stderr(err):
                self.assertEqual(module.main(), 1)
        self.assertIn("fake: Git недоступен", err.getvalue())


if __name__ == "__main__":
    unittest.main()