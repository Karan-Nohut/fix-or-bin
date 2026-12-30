"""Checks the safety guard's decisions. Runs with unittest or pytest."""

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

GUARD = Path(__file__).parents[2] / ".claude" / "hooks" / "guard.py"
spec = importlib.util.spec_from_file_location("guard", GUARD)
assert spec is not None and spec.loader is not None
guard = importlib.util.module_from_spec(spec)
sys.modules["guard"] = guard
spec.loader.exec_module(guard)

BLOCKED = (
    "git push --force origin feat/x",
    "git push -f",
    "git push -uf origin feat/x",
    "git push --force-with-lease",
    "git push origin +feat/x",
    "git push --mirror",
    "git push --all origin",
    "git -C . push --force",
    "git -c push.default=current push --force",
    "git -c core.hooksPath=/dev/null commit -m 'feat: x'",
    "git status && git push --force",
    "git status\ngit push --force",
    "bash -c 'git push --force'",
    "cmd /c git push --force",
    # Blocks, loops, assignments and wrappers
    "git add .; if ($?) { git push --force }",
    "if ($?) {git push --force}",
    "{ git push --force; }",
    "if git diff --quiet; then git push --force; fi",
    "for r in a b; do git push --force $r; done",
    "$out = git push --force 2>&1",
    "timeout 60 git push --force",
    "CI=1 git push --force",
    "if ($x) {git status} else {git push -f}",
    "$out=git push --force",
    "bash <<'EOF'\ngit push --force\nEOF",
    # A Windows path or comment at the end of a line must not hide the next line
    "Set-Location C:\\dev\\fix-or-bin\\\ngit push --force",
    "# see `git status`\ngit push --force",
    # Split over lines
    "git push \\\n  --force",
    "git push `\n  --force",
    "git push `\r\n  --force",
    # Skipping hooks
    "git commit --no-verify -m 'feat: x'",
    "git commit -n -m 'feat: x'",
    "git commit -anm 'feat: x'",
    "git commit -in -m 'feat: x'",
    "git commit -pn",
    # PowerShell runs what is inside $( ) in a double-quoted text block
    'git commit -m @"\ntext $(git push --force)\n"@',
    'git commit -m @"\ntext $(Get-Date)\n"@ --no-verify',
    "git push origin feat/x \\\n --no-verify",
    "git merge --no-verify feat/y",
    "git pull --no-verify",
    # Final test data
    "cat ../fix-or-bin-final-test/data.csv",
    r"Get-Content C:\dev\Fix-Or-Bin-Final-Test\data.csv",
)

ASKS = (
    "git push",
    "git push -u origin feat/x",
    "git push -u origin feat/x 2>&1",
    "git push origin v0.1.0",
    "git push origin --delete feat/x",
    "git push 'unclosed",
    "git config core.hooksPath other",
    "gh pr create --fill",
    "gh pr merge 3 --squash --delete-branch",
    "gh -R o/r pr merge 3",
    "gh --repo o/r release delete v1",
    "gh --repo=o/r issue close 4",
    "gh repo create fix-or-bin --private",
    "gh release create v0.1.0",
    "gh label clone o/r",
    "gh cache delete --all",
    "gh ssh-key add k.pub",
    "gh project delete 1",
    "gh run rerun 12",
    "gh api -X DELETE repos/a/b",
    "gh api --method POST repos/a/b",
    "gh api -XPATCH repos/a/b",
    "gh api repos/a/b -f name=c",
    "if ($?) { gh pr merge 3 }",
    "if ($?) {git push}",
    "gh -Ro/r pr merge 3",
)

ALLOWED = (
    "git status",
    "git commit -m 'docs: explain git push --force to main'",
    'git commit -am "feat: new item"',
    "git commit -m x # it's done",
    "git merge -n feat/y",
    "git stash push",
    "git stash show stash@{0}",
    "cp {a,b}.txt backup",
    "git switch main && git pull --ff-only",
    "git log --oneline @{u}..",
    "echo git push",
    "gh pr view 3",
    "gh pr checks 3",
    "gh pr -R o/r view 3",
    "gh repo clone a/b",
    "gh run watch 12",
    "gh auth status",
    "gh api repos/a/b",
    "gh api -X GET repos/a/b",
    "python -m pytest",
    # Text inside documents and messages is not a command
    "git commit -F - <<'EOF'\ndocs: rules\n\ngit push --force is blocked\nEOF",
    "cat > notes.md <<'EOF'\ndon't run\ngit push --force\nEOF",
    "cat <<EOF\nEOF",
    "git commit -m @'\ndocs: don't\n\ngit push --force is blocked\n'@",
)


SOURCE_BLOCKED = (
    # Downloading the source, which holds the final test records
    "curl -O https://example.invalid/openrepair/data/file.zip",
    "wget https://example.invalid/OpenRepair/Data/file.zip",
    "Invoke-WebRequest -Uri https://example.invalid/openrepair/data -OutFile a.zip",
    "git clone https://example.invalid/openrepair/data",
    "gh api repos/openrepair/data/contents",
    "python -c \"import urllib.request as u; u.urlretrieve('https://example.invalid/openrepair/data')\"",
    "curl -o a.csv https://example.invalid/OpenRepairData_v0.3.csv",
    "python - <<'EOF'\nurl = 'https://example.invalid/openrepair/data'\nEOF",
    # Running the prepare command
    "python -m fix_or_bin.prepare",
    "python -mfix_or_bin.prepare",
    "python -Im fix_or_bin.prepare",
    "uv run python -m fix_or_bin.prepare --help",
    r".venv\Scripts\python.exe -m fix_or_bin.prepare",
    r"& C:\dev\fix-or-bin\.venv\Scripts\python.exe -m fix_or_bin.prepare",
    'bash -c "python -m fix_or_bin.prepare"',
    'powershell -Command "python -m fix_or_bin.prepare"',
    "cd src && PYTHONPATH=. py -3.11 -m 'fix_or_bin.prepare'",
    "$out = python -m fix_or_bin.prepare 2>&1",
    "python src/fix_or_bin/prepare.py",
    r"py -3.11 -X utf8 src\fix_or_bin\prepare.py",
    "uv run python3.11 -u ./src/fix_or_bin/prepare.py --out data",
    # Commands that cannot be parsed
    "python -m fix_or_bin.prepare 'unclosed",
    "python -mfix_or_bin.prepare 'unclosed",
    "python src/fix_or_bin/prepare.py 'unclosed",
)

SOURCE_ALLOWED = (
    "python -m pytest tests/unit/test_prepare.py",
    "python -m mypy src/fix_or_bin/prepare.py",
    "git add src/fix_or_bin/prepare.py",
    "cat src/fix_or_bin/prepare.py",
    'git commit -m "docs: explain fix_or_bin.prepare"',
    "python -m fix_or_bin.cli lamp",
    "python -m ruff check src/fix_or_bin/prepare.py",
)


AUTO_ALLOWED = (
    "git add src tests/unit/test_guard.py",
    "git commit -m 'feat: x'",
    'git add -A && git commit -q -m "fix: handle a > b && rm in text"',
    "git add docs; git commit -m 'docs: x'\ngit status --short && git log --oneline -3",
    'git commit -m "feat: x\n\nMore detail."',
)
NOT_AUTO_ALLOWED = (
    "git status",
    "git push",
    "git merge feat/x",
    "git pull",
    "git add x && git push",
    "git add x && rm -rf y",
    "git add x | tee y",
    "git add x > y",
    "git add x & rm y",
    "git add $(rm y)",
    'git commit -m "$(rm y)"',
    'git commit -m "`rm y`"',
    "git add $FILES",
    "git add -f .env",
    "git add -Af .env",
    "git add '--force' .env",
    "git commit --amend -m 'feat: x'",
    "git commit --no-verif -m 'feat: x'",
    "git -c alias.x=y commit -m 'feat: x'",
    "GIT_DIR=y git commit -m 'feat: x'",
    "git add x && git diff --output=y",
    "git add x && git log --ext-diff",
    "./git add x",
    'git commit -m "\u201d; rm y; \u201d"',  # PowerShell also ends a string at a curly quote
    "git commit -m 'unclosed",
    'git commit -m @"\n" \'$(rm y)\' "\n"@',
    "git commit -m @'\ntext\n'@",
    "git commit -m 'x\\\" --amend'",  # PowerShell passes --amend on as an option of its own
)


def decide(command: str) -> str | None:
    result = guard.check(command)
    return result.decision if result else None


def run_hook(text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(GUARD)], input=text, capture_output=True, text=True)


class GuardTest(unittest.TestCase):
    def test_decisions(self) -> None:
        for expected, commands in (("deny", BLOCKED), ("ask", ASKS), (None, ALLOWED)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(decide(command), expected)

    def test_source_data_is_left_to_the_user(self) -> None:
        for expected, commands in (("deny", SOURCE_BLOCKED), (None, SOURCE_ALLOWED)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(decide(command), expected)

    def test_source_data_reason(self) -> None:
        result = guard.check("python -m fix_or_bin.prepare")
        assert result is not None
        self.assertIn("Only the user downloads", result.reason)
        self.assertIn("final test records", result.reason)

    def test_only_plain_local_git_is_approved_without_asking(self) -> None:
        root = str(guard.PROJECT_ROOT)
        for expected, commands in ((True, AUTO_ALLOWED), (False, NOT_AUTO_ALLOWED)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(guard.is_plain_local_git(command, root), expected)
        self.assertTrue(guard.is_plain_local_git("git add x", root + "/src"))
        self.assertFalse(guard.is_plain_local_git("git add x", root + "-other"))

    def test_hook_approves_a_commit_but_asks_before_a_push(self) -> None:
        for command, expected in (("git commit -m 'feat: x'", "allow"), ("git add x && git push", "ask")):
            event = {"tool_input": {"command": command}, "cwd": str(guard.PROJECT_ROOT)}
            run = subprocess.run([sys.executable, "-I", GUARD], input=json.dumps(event).encode(), capture_output=True)
            answer = json.loads(run.stdout)["hookSpecificOutput"]
            self.assertEqual(answer["permissionDecision"], expected)

    def test_command_after_a_document_is_still_checked(self) -> None:
        self.assertEqual(decide("cat <<'EOF' > a.md\ntext\nEOF\ngit push --force"), "deny")

    def test_strictest_decision_wins(self) -> None:
        self.assertEqual(decide("gh pr create --fill; git push --force"), "deny")

    def test_hook_output(self) -> None:
        for command, expected in (("git push --force", "deny"), ("git push", "ask")):
            with self.subTest(command=command):
                run = run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}))
                self.assertEqual(run.returncode, 0, run.stderr)
                output = json.loads(run.stdout)["hookSpecificOutput"]
                self.assertEqual(output["hookEventName"], "PreToolUse")
                self.assertEqual(output["permissionDecision"], expected)

    def test_hook_is_silent_for_normal_work(self) -> None:
        run = run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}}))
        self.assertEqual((run.returncode, run.stdout), (0, ""))

    def test_bad_input_blocks(self) -> None:
        self.assertEqual(run_hook("not json").returncode, 2)


if __name__ == "__main__":
    unittest.main()
