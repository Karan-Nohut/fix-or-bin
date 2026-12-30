"""Blocks or asks about risky git, GitHub, source-data and final-test commands.

It also stops changes to folders outside the project (see outside.py), and approves plain local
git adds and commits, so that only pushes and merges ask.

Claude Code runs this before every shell command (see .claude/settings.json).
It reads the command text only. The hooks in .githooks protect main itself,
because git knows exactly what is being committed or pushed.

This catches ordinary mistakes. It is not a security boundary: a script or an
unusual command can still get around it.
"""

import json
import os
import re
import shlex
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))  # python -I leaves the script's folder out
import outside

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTSIDE_REASONS = {
    "deny": "This would change files outside the project, so ask the user to do it.",
    "ask": "This deletes a folder named by a variable the guard cannot read, so check it first.",
}
FINAL_TEST_FOLDER = "fix-or-bin-final-test"
SOURCE_MARKERS = ("openrepair/data", "openrepairdata_v")  # the download holds the final test records
SOURCE_REASON = "Only the user downloads the repair source or prepares it, because it contains the final test records."
PREPARE_MODULE = "fix_or_bin.prepare"
PYTHON_NAME = re.compile(r"(python|py)[\d.]*w?")
MODULE_FLAG = re.compile(r"-[bBdEhiIOPqRsSuvx]*m")  # Python lets flags be joined, as in -Im
PREPARE_FILE = re.compile(r"(^|[\\/])fix_or_bin[\\/]prepare\.py$")
UNREADABLE_PREPARE = re.compile(
    r"-m\s*['\"]?fix_or_bin\.prepare\b|\b(python|py)[\d.]*(\.exe)?['\"]?\s+['\"]?\S*fix_or_bin[\\/]prepare\.py"
)
# Plain local git, which the user has approved in advance. Anything the pattern does not cover is handled as usual,
# so it leaves out variables, substitutions, pipes, redirects, text blocks and quotes that PowerShell reads differently.
PLAIN_WORD = r"""(?:[\w./:=,+*~^-]|'[^'"\\\u2018-\u201f]*'|"[^"$`\\\u2018-\u201f]*")+"""
PLAIN_GIT = rf"git[ \t]+(?:add|commit|status|diff|log)(?:[ \t]+{PLAIN_WORD})*[ \t]*"
PLAIN_GIT_ONLY = re.compile(rf"\s*{PLAIN_GIT}(?:(?:&&|;|\n)[ \t]*{PLAIN_GIT})*\s*", re.ASCII)
# Git accepts shortened options, so these are the shortest forms worth stopping at.
NEEDS_A_LOOK = {
    "add": re.compile(r"-[A-Za-z]*f|--f"),
    "commit": re.compile(r"--am|--no-v"),
    "diff": re.compile(r"--ou|--ext|--textc"),
    "log": re.compile(r"--ou|--ext|--textc"),
}
SHELLS = {"bash", "sh", "zsh", "cmd", "powershell", "pwsh"}
LEADING_WORDS = {
    "!",
    "command",
    "do",
    "elif",
    "else",
    "env",
    "exec",
    "if",
    "nohup",
    "sudo",
    "then",
    "time",
    "until",
    "while",
}
GIT_OPTIONS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
PUSH_EVERYTHING = {"--mirror", "--all", "--branches"}
GH_LOCAL = {"alias", "auth", "browse", "completion", "config", "extension", "help", "search", "status", "version"}
GH_READ_ONLY = {"checkout", "checks", "diff", "download", "list", "status", "view", "watch"}

LINE_CONTINUATION = re.compile(r"(?<=\s)[\\`]\r?\n")  # the space rules out paths like C:\dev\
POWERSHELL_TEXT_BLOCK = re.compile(r"@(['\"])\r?\n.*?\r?\n\1@", re.DOTALL)
SHELL_TEXT_BLOCK = re.compile(r"(<<-?\s*(['\"]?)(\w+)\2[^\n]*)\n(?:.*?\n)?[ \t]*\3(?!\w)", re.DOTALL)


@dataclass(frozen=True)
class Result:
    decision: str
    reason: str


def deny(reason: str) -> Result:
    return Result("deny", reason)


def ask(reason: str) -> Result:
    return Result("ask", reason)


def drop_shell_block(match: re.Match[str]) -> str:
    """Drop the block's text, unless it is being fed to a shell to run."""
    before = re.split(r"[;&|\n]", match.string[: match.start()])[-1].split()
    runs_as_code = bool(before) and program_name(before[0]) in SHELLS
    return match.group(0) if runs_as_code else match.group(1)


def without_documents(command: str) -> str:
    """Join continued lines and drop text blocks, which hold prose rather than commands."""
    command = LINE_CONTINUATION.sub(" ", command)
    # PowerShell runs $( ) inside a double-quoted block, so those commands are kept and checked at the end.
    blocks = [match.group(0) for match in POWERSHELL_TEXT_BLOCK.finditer(command) if match.group(1) == '"']
    run_inside = [inner for block in blocks for inner in re.findall(r"\$\(([^)]*)\)", block)]
    command = "\n".join([POWERSHELL_TEXT_BLOCK.sub(" TEXT ", command), *run_inside])
    return SHELL_TEXT_BLOCK.sub(drop_shell_block, command)


def split_commands(text: str) -> Iterator[list[str]]:
    """Yield each simple command as a list of words, respecting quotes."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    lexer.escape = ""  # keep Windows backslashes
    words: list[str] = []
    for word in lexer:
        is_separator = bool(word) and set(word) <= set(";&|()\n{}")
        opens_block = word.count("{") > word.count("}") and word.startswith("{")
        closes_block = word.count("}") > word.count("{") and word.endswith("}")
        if (is_separator or opens_block) and words:
            yield words
            words = []
        if is_separator:
            continue
        words.append(word[1:] if opens_block else word[:-1] if closes_block else word)
        if closes_block:
            yield words
            words = []
    if words:
        yield words


def program_name(word: str) -> str:
    return re.split(r"[\\/]", word)[-1].lower().removesuffix(".exe")


def strip_prefixes(words: list[str]) -> list[str]:
    """Drop whatever comes before the program: keywords, wrappers and assignments."""
    while words:
        if re.match(r"^\$\w+=.", words[0]):  # PowerShell: $out=git push
            words = [words[0].partition("=")[2], *words[1:]]
        elif re.match(r"^\$?\w+=", words[0]) or program_name(words[0]) in LEADING_WORDS:
            words = words[1:]
        elif words[0].startswith("$") and words[1:2] == ["="]:
            words = words[2:]
        elif program_name(words[0]) == "timeout":
            words = words[1:]
            while words and re.match(r"^(-|\d)", words[0]):
                words = words[1:]
        else:
            break
    return words


def check_git(args: list[str]) -> Result | None:
    while args and args[0].startswith("-"):
        takes_value = args[0] in GIT_OPTIONS_WITH_VALUE
        if takes_value and any("core.hookspath" in arg.lower() for arg in args[1:2]):
            return deny("Turning off the git hooks is blocked in this project.")
        args = args[2:] if takes_value else args[1:]
    if not args:
        return None
    subcommand, rest = args[0], args[1:]
    skips_hooks = "--no-verify" in rest or (
        subcommand == "commit" and any(re.match(r"^-[aeiopqsvz]*n", arg) for arg in rest)
    )
    if skips_hooks:
        return deny("Skipping the git checks is blocked in this project.")
    if subcommand == "config" and any("core.hookspath" in arg.lower() for arg in rest):
        return ask("This changes which git checks run.")
    if subcommand == "push":
        for arg in rest:
            if arg.startswith(("--force", "+")) or arg in PUSH_EVERYTHING or re.match(r"^-[uqvnd46]*f", arg):
                return deny("Force pushes and pushing every branch at once are blocked in this project.")
        return ask("This uploads commits to GitHub.")
    return None


def api_method(args: list[str]) -> str:
    for index, arg in enumerate(args):
        if arg in {"-X", "--method"}:
            return args[index + 1].upper() if index + 1 < len(args) else "UNKNOWN"
        if arg.startswith("--method="):
            return arg.removeprefix("--method=").upper()
        if arg.startswith("-X"):
            return arg.removeprefix("-X").upper()
    return "GET"


def without_repo_option(args: list[str]) -> list[str]:
    kept: list[str] = []
    skip_next = False
    for arg in args:
        if skip_next:
            skip_next = False
        elif arg in {"-R", "--repo"}:
            skip_next = True
        elif not arg.startswith(("--repo=", "-R")):
            kept.append(arg)
    return kept


def check_gh(args: list[str]) -> Result | None:
    args = without_repo_option(args)
    if not args or args[0] in GH_LOCAL or args[0].startswith("-"):
        return None
    if args[0] == "api":
        sends_data = any(re.match(r"^(-f|-F|--field|--raw-field|--input)", arg) for arg in args)
        if sends_data or api_method(args) != "GET":
            return ask("This may change something on GitHub.")
        return None
    if len(args) < 2 or args[1] in GH_READ_ONLY or args[:2] == ["repo", "clone"]:
        return None
    return ask(f"This may change something on GitHub (gh {args[0]} {args[1]}).")


def script_argument(args: list[str]) -> str:
    """Return the file Python was asked to run, or "" if it runs a module or inline code."""
    index = 0
    while index < len(args) and args[index].startswith("-"):
        if args[index].startswith("-c") or MODULE_FLAG.match(args[index]):
            return ""
        index += 2 if args[index] in {"-W", "-X"} else 1
    return args[index] if index < len(args) else ""


def runs_prepare(words: list[str]) -> bool:
    for index, word in enumerate(words):
        rest = words[index + 1 :]
        joined = MODULE_FLAG.match(word)
        if joined and (word[joined.end() :] or "".join(rest[:1])) == PREPARE_MODULE:
            return True
        if PYTHON_NAME.fullmatch(program_name(word)) and PREPARE_FILE.search(script_argument(rest)):
            return True
    return False


def check_words(words: list[str]) -> Result | None:
    words = strip_prefixes(words)
    if not words:
        return None
    if runs_prepare(words):
        return deny(SOURCE_REASON)
    program, args = program_name(words[0]), words[1:]
    if program == "git":
        return check_git(args)
    if program == "gh":
        return check_gh(args)
    if program in SHELLS:
        for index, arg in enumerate(args):
            if arg.lower() in {"-c", "-lc", "/c", "-command"}:
                return check_commands(" ".join(args[index + 1 :]))
    return None


def project_context(cwd: str | None = None) -> outside.Context:
    temp = tempfile.gettempdir()
    return outside.Context(
        root=str(PROJECT_ROOT),
        temps=(temp, os.path.realpath(temp)),  # Windows may report a short 8.3 name
        home=str(Path.home()),
        environ=os.environ,
        cwd=cwd or str(PROJECT_ROOT),
    )


def strictest(results: list[Result | None]) -> Result | None:
    found = [result for result in results if result]
    return next((result for result in found if result.decision == "deny"), found[0] if found else None)


def check(command: str, context: outside.Context | None = None) -> Result | None:
    """Return the strictest decision for a command, or None if it is fine."""
    # outside.check follows nested shells itself, so it runs once, on the whole command.
    decision = outside.check(without_documents(command), context or project_context(), strip_prefixes)
    changes_outside = Result(decision, OUTSIDE_REASONS[decision]) if decision else None
    return strictest([check_commands(command), changes_outside])


def check_commands(command: str) -> Result | None:
    """Apply the rules that do not depend on folders or variables."""
    if FINAL_TEST_FOLDER in command.lower():
        return deny("The final test data is off limits. Only the user runs it, at the end of a milestone.")
    if any(marker in command.lower() for marker in SOURCE_MARKERS):
        return deny(SOURCE_REASON)
    command = without_documents(command)
    try:
        results = [check_words(words) for words in split_commands(command)]
    except ValueError:
        if UNREADABLE_PREPARE.search(command):
            return deny(SOURCE_REASON)
        if re.search(r"\bgit\b.*(\bpush\b|--no-verify)|\bgh\b", command, re.DOTALL):
            return ask("This command may upload to GitHub, but it could not be read reliably.")
        return None
    return strictest(results)


def is_plain_local_git(command: str, cwd: str) -> bool:
    """True for ordinary adds and commits in the project, which need no permission prompt."""
    root, folder = outside.comparable(str(PROJECT_ROOT)), outside.comparable(cwd)
    if folder != root and not folder.startswith(root + "/"):
        return False
    if not PLAIN_GIT_ONLY.fullmatch(command):
        return False
    subcommands = set()
    for match in re.finditer(PLAIN_GIT, command, re.ASCII):
        _, subcommand, *args = shlex.split(match.group())
        subcommands.add(subcommand)
        look = NEEDS_A_LOOK.get(subcommand)
        if look and any(look.match(arg) for arg in args):
            return False
    return bool(subcommands & {"add", "commit"})


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        command, cwd = event["tool_input"]["command"], event.get("cwd")
        result = check(command, project_context(cwd))
        if result is None and cwd and is_plain_local_git(command, cwd):
            result = Result("allow", "Plain local git command.")
    except Exception as error:  # any failure must block, not let the command through
        print(f"The safety guard failed, so the command was blocked: {error!r}", file=sys.stderr)
        return 2
    if result:
        output = {
            "hookEventName": "PreToolUse",
            "permissionDecision": result.decision,
            "permissionDecisionReason": result.reason,
        }
        print(json.dumps({"hookSpecificOutput": output}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
