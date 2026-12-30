"""Checks the git hooks against temporary local repositories. No network needed."""

import subprocess
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).parents[2] / ".githooks"


class GitHooksTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name) / "repo"
        remote = Path(temporary.name) / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        for key, value in (
            ("user.name", "Test"),
            ("user.email", "test@example.com"),
            ("commit.gpgsign", "false"),
            ("core.hooksPath", HOOKS.as_posix()),
        ):
            self.git("config", key, value)
        self.git("remote", "add", "origin", str(remote))
        # The first commit on main happens before the project's hooks are in use.
        self.ok("commit", "--no-verify", "--allow-empty", "-q", "-m", "chore: start")

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True)

    def ok(self, *args: str) -> None:
        run = self.git(*args)
        self.assertEqual(run.returncode, 0, run.stderr)

    def rejected(self, *args: str, reason: str) -> None:
        run = self.git(*args)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(reason, run.stderr)

    def commit(self, message: str = "feat: change") -> None:
        self.ok("commit", "--allow-empty", "-q", "-m", message)

    def test_first_upload_of_main_works_then_main_is_closed(self) -> None:
        self.ok("push", "-q", "-u", "origin", "main")
        self.ok("switch", "-q", "-c", "feat/x")
        self.commit()
        self.rejected("push", "origin", "feat/x:main", reason="Pushing to main is blocked")
        self.rejected("push", "origin", ":main", reason="Pushing to main is blocked")

    def test_commit_on_main_is_rejected(self) -> None:
        self.rejected("commit", "--allow-empty", "-m", "feat: x", reason="Commits to main are blocked")

    def test_merge_commit_on_main_is_rejected(self) -> None:
        self.ok("switch", "-q", "-c", "feat/x")
        self.commit()
        self.ok("switch", "-q", "main")
        self.rejected("merge", "--no-ff", "--no-edit", "feat/x", reason="Commits to main are blocked")

    def test_branch_can_be_pushed_updated_and_deleted(self) -> None:
        self.ok("push", "-q", "origin", "main")
        self.ok("switch", "-q", "-c", "feat/x")
        self.commit()
        self.ok("push", "-q", "-u", "origin", "feat/x")
        self.commit("fix: another change")
        self.ok("push", "-q")
        self.ok("push", "-q", "origin", "--delete", "feat/x")

    def test_force_push_is_rejected(self) -> None:
        self.ok("switch", "-q", "-c", "feat/x")
        self.commit()
        self.ok("push", "-q", "-u", "origin", "feat/x")
        self.ok("commit", "--amend", "--allow-empty", "-q", "-m", "feat: rewritten")
        self.rejected("push", "--force", "origin", "feat/x", reason="Force pushes are blocked")

    def test_commit_message_format(self) -> None:
        self.ok("switch", "-q", "-c", "feat/x")
        self.commit("feat(search): match faults by meaning")
        for message in ("updated stuff", "Feat: capital", "feat:no space", "fix: full stop.", "feat: " + "x" * 70):
            with self.subTest(message=message):
                self.rejected("commit", "--allow-empty", "-m", message, reason="Rejected")


if __name__ == "__main__":
    unittest.main()
