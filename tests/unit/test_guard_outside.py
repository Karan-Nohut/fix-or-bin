"""Checks that the safety guard keeps agents' changes inside the project.

Commands are only passed to the guard as text. Nothing here runs them.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).parents[2]
GUARD = ROOT / ".claude" / "hooks" / "guard.py"
spec = importlib.util.spec_from_file_location("guard_for_outside_tests", GUARD)
assert spec is not None and spec.loader is not None
guard = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = guard
spec.loader.exec_module(guard)

REASON = "This would change files outside the project, so ask the user to do it."


def windows_context(**environ: str) -> "guard.outside.Context":
    return guard.outside.Context(
        root=r"C:\work\project",
        temps=(r"C:\Users\someone\AppData\Local\Temp",),
        home=r"C:\Users\someone",
        environ=environ,
        cwd=r"C:\work\project",
    )


def linux_context() -> "guard.outside.Context":
    root = "/home/runner/work/project"
    return guard.outside.Context(root=root, temps=("/tmp",), home="/home/runner", environ={}, cwd=root)


DENIED = (
    # uv
    r"UV_PROJECT_ENVIRONMENT=C:\other-project\.venv uv sync",
    "export UV_PROJECT_ENVIRONMENT=/c/other-project/.venv && uv sync",
    "export UV_PROJECT_ENVIRONMENT=/c/other-project/.venv; uv run pytest",
    r'$env:UV_PROJECT_ENVIRONMENT = "C:\other-project\.venv"; uv sync',
    r"$env:UV_PROJECT_ENVIRONMENT='C:\other-project\.venv'; uv add requests",
    "UV_PROJECT_ENVIRONMENT=../elsewhere uv remove requests",
    "env UV_PROJECT_ENVIRONMENT=~/envs/x uv lock",
    r"uv sync --project C:\other-project",
    "uv --directory /c/other-project sync",
    "uv run --directory=../other pytest",
    r"uv venv C:\other-project\.venv",
    "uv venv --python 3.11 /c/other-project/.venv",
    r"uv pip install --target C:\other-project\lib requests",
    "uv pip install --prefix=/c/other-project requests",
    r"uv pip sync --python C:\other-project\.venv\Scripts\python.exe requirements.txt",
    "uv pip uninstall --system requests",
    "cd /c/other-project && uv sync",
    r"python -m uv sync --project C:\other-project",
    r"uv run rm -rf C:\other-project",
    # Delete, move and write
    r"rm C:\other-project\a.txt",
    "rm -rf /c/other-project",
    "rm -rf ~/notes",
    "rm -rf $HOME/notes",
    'rm -rf "${HOME}/my notes"',
    r'Remove-Item -Recurse -Force "$env:USERPROFILE\My Documents"',
    r"rm -rf C:\work\project-other",
    r"rm -rf C:\work\project\..\other",
    "rm -rf ..",
    "rm -rf ../*",
    "rmdir /s /q C:\\other-project",
    r"rd C:\other-project",
    r"del /q C:\other-project\a.txt",
    r"erase C:\other-project\a.txt",
    "unlink /c/other-project/a",
    r"mv C:\other-project\a data/a",
    r"mv data/a C:\other-project\a",
    r"move /Y data\a C:\other-project",
    "cp data/a.csv /c/other-project/a.csv",
    "cp -t /c/other-project data/a.csv",
    r"copy data\a.csv C:\other-project",
    "touch /c/other-project/a",
    "mkdir -p /c/other-project/data",
    r"md C:\other-project",
    "echo x | tee /c/other-project/a",
    "echo x | tee -a ~/.bashrc",
    "truncate -s 0 /c/other-project/a",
    "ln -s data/a /c/other-project/a",
    "sed -i 's/a/b/' /c/other-project/a",
    "sed -i.bak -e s/a/b/ /c/other-project/a",
    r"xcopy data C:\other-project /E",
    r"robocopy data C:\other-project /MIR",
    r"robocopy C:\other-project data /MOVE",
    r"Remove-Item -Path C:\other-project",
    r"Remove-Item -LiteralPath:C:\other-project\a",
    r"ri C:\other-project\a",
    r"Remove-Item data\a, C:\other-project\b",
    r"Move-Item -Path C:\other-project\a -Destination data",
    r"mi data\a C:\other-project",
    r"Copy-Item data\a -Destination C:\other-project",
    r"cpi -Destination:C:\other-project -Path data\a",
    r"Copy-Item data\a C:\other-project",
    r"New-Item -ItemType Directory -Path C:\other-project",
    r"ni C:\other-project\a",
    r"New-Item -Path C:\other-project -Name a.txt",
    r"Set-Content -Path C:\other-project\a -Value x",
    r"Add-Content C:\other-project\a x",
    r"Clear-Content C:\other-project\a",
    r"'x' | Out-File -FilePath C:\other-project\a",
    r"Rename-Item C:\other-project\a b",
    r"icacls C:\other-project /grant Everyone:F",
    r"cmd /c del C:\other-project\a",
    # Redirections
    r"echo x > C:\other-project\a",
    "echo x >> /c/other-project/a",
    "python -m pytest 2> /c/other-project/log",
    "python -m pytest &>/c/other-project/log",
    "echo x >~/a",
    'echo x > "/c/other-project/my file.txt"',
    "cat > /c/other-project/a <<'EOF'\ntext\nEOF",
    # Git
    r"git -C C:\other-project commit -m x",
    "git -C /c/other-project reset --hard",
    "git -C .. clean -fd",
    "cd /c/other-project && git checkout main",
    r"Set-Location C:\other-project; git pull",
    "pushd ../other; git stash",
    # Changed directory
    "cd .. && rm -rf build",
    "sl ..; Remove-Item -Recurse build",
    'cd "/c/other project" && touch a',
    # A quoted folder ending in a backslash must not hide what follows
    'cd "C:\\work\\project\\"; rm C:\\other-project\\a',
    'ls ".\\data\\"; rm /c/other-project/a',
    'rm "$(pwd)/../other"',
    # Nested and wrapped
    'bash -c "rm -rf /c/other-project"',
    r'powershell -Command "Remove-Item C:\other-project"',
    r"pwsh -c Remove-Item -Recurse 'C:\other project'",
    "bash <<'EOF'\nrm -rf /c/other-project\nEOF",
    "timeout 60 rm -rf /c/other-project",
    "if ($x) { Remove-Item C:\\other-project }",
    "for f in a; do rm /c/other-project/$f; done",
    "echo $(rm -rf /c/other-project)",
    "true\nrm -rf /c/other-project",
    r"Get-ChildItem | ForEach-Object { Remove-Item C:\other-project\a }",
    r"ls | % { Set-Content C:\other-project\a x }",
    r"ls | %{Remove-Item C:\other-project\a}",
    r"gci | ? { $_.Length } | % -Begin { $n = 1 } -Process { Remove-Item C:\other-project\a }",
    r"Set-Content -Value '{' -Path C:\other-project\a",
    "nohup touch /c/other-project/a",
)

ASKED = (
    "rm -rf $BUILD_DIR",
    'rm -r "$dir/cache"',
    "Remove-Item -Recurse -Force $target",
    r"Remove-Item $env:SOMEWHERE\x -Recurse",
    'bash -c "rm -rf $X"',
)

ALLOWED = (
    "rm -rf .pytest_cache",
    "mkdir -p data/tmp",
    'rm -rf "$(pwd)/build"',
    "python -m pytest -q 2>&1 | tail -5",
    "cat C:/other/file.txt",
    "ls /c/other > out.txt",
    "cp /c/other/a.csv data/a.csv",
    r"Copy-Item C:\other\a.csv",
    r"robocopy C:\other data /E",
    "source .venv/Scripts/activate",
    "rm /tmp/a",
    "echo x > /tmp/a.log",
    r"echo x > C:\Users\someone\AppData\Local\Temp\a.log",
    'rm -rf "$TEMP/build"',
    "ls > /dev/null 2>&1",
    "dir > NUL",
    "Get-Item x 2>$null",
    "echo x >&2",
    r"rm -rf C:\work\project\data",
    "rm -rf /c/work/project/data",
    r"rm -rf c:\WORK\Project\data",
    "cd src && rm -rf build",
    "cd /c/other-project && git status",
    "git -C /c/other-project log --oneline",
    "git -C /c/other-project diff",
    "git -C /c/other-project stash list",
    "(cd /c/other-project && ls); rm -rf build",
    "pushd /c/other-project; ls; popd; touch a",
    "rm $file",
    "rm -f data/$name",
    "echo x > $LOG",
    r"Remove-Item Env:\UV_PROJECT_ENVIRONMENT",
    "sed 's/a/b/' /c/other-project/a",
    "sed -n -i s/a/b/ data/a",
    r"icacls C:\other-project",
    "uv --version",
    "uv tree",
    "uv help sync",
    "uv sync --help",
    "uv pip list",
    "uv sync",
    "uv run python -m pytest",
    "uv run --python 3.11 pytest",
    "uv venv .venv",
    "uv pip install --python 3.11 requests",
    "UV_PROJECT_ENVIRONMENT=.venv uv sync",
    # Quoted text is not a command
    'git commit -m "explain rm -rf /c/x"',
    "git commit -m 'docs: never cd /c/x && git reset'",
    r'echo "a > C:\x"',
    "echo 'x; rm -rf /c/x'",
    r'echo "say \"rm -rf /c/x\" > /c/x"',
    "git commit -F - <<'EOF'\nrm -rf /c/x > /c/y\nEOF",
    "git commit -m @'\nrm -rf C:\\x\n'@",
    "git commit -m \"$(cat <<'EOF'\ndon't run rm -rf /c/x\nEOF\n)\"",
    "ls # rm -rf /c/x",
    "grep -n 'a > /c/x' notes.md",
)


class OutsideTest(unittest.TestCase):
    def assert_decisions(self, expected: str | None, commands: tuple[str, ...], context: object) -> None:
        for command in commands:
            with self.subTest(command=command):
                result = guard.check(command, context)
                self.assertEqual(result.decision if result else None, expected)

    def test_denied(self) -> None:
        self.assert_decisions("deny", DENIED, windows_context())

    def test_asked(self) -> None:
        self.assert_decisions("ask", ASKED, windows_context())

    def test_allowed(self) -> None:
        self.assert_decisions(None, ALLOWED, windows_context())

    def test_reason(self) -> None:
        result = guard.check("rm -rf /c/other-project", windows_context())
        assert result is not None
        self.assertEqual(result.reason, REASON)

    def test_environment_variable_pointing_outside(self) -> None:
        context = windows_context(UV_PROJECT_ENVIRONMENT=r"C:\other-project\.venv")
        changing = ("uv sync", "uv run pytest", "uv add x", "uv remove x", "uv venv", "uv lock", "uv pip install x")
        self.assert_decisions("deny", changing, context)
        reading = ("uv --version", "uv tree", "uv help", "uv pip list", "python -m pytest")
        self.assert_decisions(None, reading, context)

    def test_inline_value_overrides_the_environment(self) -> None:
        context = windows_context(UV_PROJECT_ENVIRONMENT=r"C:\other-project\.venv")
        overrides = (
            "UV_PROJECT_ENVIRONMENT=.venv uv sync",
            "export UV_PROJECT_ENVIRONMENT=.venv && uv sync",
            r'$env:UV_PROJECT_ENVIRONMENT = "C:\work\project\.venv"; uv sync',
            "unset UV_PROJECT_ENVIRONMENT; uv sync",
            r"Remove-Item Env:UV_PROJECT_ENVIRONMENT; uv sync",
            "UV_PROJECT_ENVIRONMENT= uv sync",
        )
        self.assert_decisions(None, overrides, context)
        self.assert_decisions("deny", ("UV_PROJECT_ENVIRONMENT=.venv ls; uv sync",), context)

    def test_event_folder_is_used_for_relative_paths(self) -> None:
        context = replace(windows_context(), cwd=r"C:\other-project")
        self.assert_decisions("deny", ("rm -rf build", "uv sync", "git commit -m x"), context)
        self.assert_decisions(None, ("git status", "cd /c/work/project && rm -rf build"), context)

    def test_nested_shell_keeps_folder_and_variables(self) -> None:
        context = windows_context(UV_PROJECT_ENVIRONMENT=r"C:\other-project\.venv")
        inherited = (
            'cd src && bash -c "touch ../a"',
            'UV_PROJECT_ENVIRONMENT=.venv bash -c "uv sync"',
            'export UV_PROJECT_ENVIRONMENT=.venv; bash -c "uv sync"',
        )
        self.assert_decisions(None, inherited, context)
        in_source = replace(windows_context(), cwd=r"C:\work\project\src")
        self.assert_decisions(None, ('bash -c "touch ../a"',), in_source)
        nested = ('bash -c "git push --force"', "bash -c \"bash -c 'python -m fix_or_bin.prepare'\"")
        self.assert_decisions("deny", nested, context)

    def test_linux_project_root(self) -> None:
        context = linux_context()
        inside = ("rm -rf .pytest_cache", "rm -rf /home/runner/work/project/data", "touch /tmp/a", "uv sync")
        self.assert_decisions(None, inside, context)
        outside = ("rm -rf /home/runner/other", "rm -rf ..", r"rm C:\other-project\a", "echo x > ~/a")
        self.assert_decisions("deny", outside, context)


class HookTest(unittest.TestCase):
    def decide(self, command: str, cwd: str = str(ROOT), **extra: str) -> str | None:
        environ = {name: value for name, value in os.environ.items() if name.upper() != "UV_PROJECT_ENVIRONMENT"}
        event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd}
        run = subprocess.run(
            [sys.executable, "-I", str(GUARD)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=environ | extra,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)["hookSpecificOutput"]["permissionDecision"] if run.stdout else None

    def test_outside_is_denied(self) -> None:
        self.assertEqual(self.decide(r"rm -rf C:\other-project"), "deny")

    def test_environment_is_read(self) -> None:
        self.assertEqual(self.decide("uv sync", UV_PROJECT_ENVIRONMENT=r"C:\other-project"), "deny")
        self.assertIsNone(self.decide("uv sync"))

    def test_event_folder_is_read(self) -> None:
        self.assertEqual(self.decide("touch a", cwd=r"C:\other-project"), "deny")

    def test_project_and_temp_are_allowed(self) -> None:
        temp = Path(tempfile.gettempdir()) / "a.log"
        for command in ("mkdir -p data/tmp", f'echo x > "{temp}"', f'rm "{ROOT / "data" / "a"}"'):
            with self.subTest(command=command):
                self.assertIsNone(self.decide(command))


if __name__ == "__main__":
    unittest.main()
