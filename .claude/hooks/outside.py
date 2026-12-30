"""Finds commands that would change files outside the project, for guard.py.

Paths are compared as text and the disk is not searched, so this is quick and
never touches the network. Like the rest of the guard, it catches ordinary
mistakes and is not a security boundary.
"""

import ntpath
import posixpath
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace

UV_VARIABLE = "UV_PROJECT_ENVIRONMENT"
NOWHERE = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty", "nul", "nul:", "$null"}

VARIABLE = re.compile(r"^~(?=$|[\\/])|\$\{(?:env:)?(\w+)\}|\$(?:env:)?(\w+)|%(\w+)%", re.IGNORECASE)
WINDOWS_PATH_START = re.compile(r"^([A-Za-z]:|\.{0,2}\\|~\\|\$[\w:]+\\)")
UV_ASSIGNMENT = re.compile(rf"^\$env:{UV_VARIABLE}(?:=(.*))?$", re.IGNORECASE)

CHANGE_FOLDER = {"cd", "chdir", "pushd", "set-location", "sl", "push-location"}
RETURN_FOLDER = {"popd", "pop-location"}
SHELL_FLAGS = {"-c", "-lc", "/c", "//c", "-command"}

DELETERS = {"rm", "rmdir", "rd", "del", "erase", "remove-item", "ri"}
EVERY_PATH = DELETERS | {"unlink", "mv", "move", "move-item", "mi", "touch", "mkdir", "md", "truncate", "tee"}
FIRST_PATH = {"new-item", "ni", "set-content", "add-content", "ac", "clear-content", "clc"}
FIRST_PATH |= {"out-file", "rename-item", "rni", "ren", "icacls"}
COPIERS = {"cp", "copy", "copy-item", "cpi", "ln", "xcopy", "robocopy"}
CMD_PROGRAMS = {"del", "erase", "rd", "rmdir", "md", "xcopy", "robocopy", "copy", "move", "icacls", "ren"}
CMD_SWITCH = re.compile(r"^//?[A-Za-z?]{1,8}(:.*)?$")
TAKES_LIST = {"remove-item", "ri", "move-item", "mi", "copy-item", "cpi", "new-item", "ni", "set-content"}
TAKES_LIST |= {"add-content", "clear-content"}
ICACLS_CHANGES = {"/grant", "/deny", "/remove", "/reset", "/setowner", "/inheritance", "/restore"}
ICACLS_CHANGES |= {"/setintegritylevel", "/save", "/substitute"}
OPTIONS_WITH_VALUE = {
    "touch": {"-d", "-r", "-t", "--date", "--reference"},
    "mkdir": {"-m", "--mode"},
    "truncate": {"-s", "-r", "--size", "--reference"},
}

# PowerShell parameters may be shortened, so paths come first to win a tie.
PATH_PARAMETERS = ("path", "literalpath", "filepath")
VALUE_PARAMETERS = ("value", "itemtype", "name", "newname", "encoding", "filter", "include", "exclude")
VALUE_PARAMETERS += ("inputobject", "width", "delimiter", "erroraction", "warningaction")
SWITCH_PARAMETERS = ("recurse", "force", "confirm", "whatif", "append", "passthru", "nonewline", "verbose")
PARAMETERS = (*PATH_PARAMETERS, "destination", *VALUE_PARAMETERS, *SWITCH_PARAMETERS)

UV_CHANGES = {"sync", "run", "add", "remove", "venv", "lock", "upgrade"}
UV_PIP_CHANGES = {"install", "uninstall", "sync"}
UV_OPTIONS_WITH_VALUE = set(
    [
        "--project",
        "--directory",
        "--color",
        "--cache-dir",
        "--config-file",
        "--python",
        "-p",
        "--with",
        "--with-requirements",
        "--with-editable",
        "--extra",
        "--group",
        "--no-group",
        "--only-group",
        "--env-file",
        "--package",
        "--index",
        "--index-url",
        "--extra-index-url",
        "--default-index",
        "--find-links",
        "-f",
        "--target",
        "-t",
        "--prefix",
        "-r",
        "--requirement",
        "--requirements",
        "-c",
        "--constraint",
        "-e",
        "--editable",
        "--prompt",
        "--python-version",
        "--link-mode",
    ]
)

GIT_CHANGES = {"add", "commit", "reset", "checkout", "switch", "restore", "clean", "merge", "rebase"}
GIT_CHANGES |= {"stash", "rm", "mv", "pull"}


@dataclass(frozen=True)
class Context:
    root: str
    temps: tuple[str, ...]
    home: str
    environ: Mapping[str, str]
    cwd: str


@dataclass
class State:
    """What earlier parts of the command line have changed."""

    cwd: str | None  # None once it moves somewhere that cannot be worked out
    uv_environment: str | None
    folders: list[str | None] = field(default_factory=list)


@dataclass
class Command:
    words: list[str] = field(default_factory=list)
    redirects: list[str] = field(default_factory=list)
    substitutions: list[str] = field(default_factory=list)


Strip = Callable[[list[str]], list[str]]


def closing_parenthesis(text: str, start: int) -> int:
    depth, quote = 1, ""
    for index in range(start, len(text)):
        char = text[index]
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char in "()":
            depth += 1 if char == "(" else -1
            if depth == 0:
                return index
    return len(text)


def is_escape(char: str, following: str, word: str) -> bool:
    """Tell an escape from the backslash in a Windows path or PowerShell's backtick."""
    if char == "\\":
        # In "C:\folder\" the last backslash belongs to the path and the quote still closes it.
        if WINDOWS_PATH_START.match(word):
            return False
        return following != "" and following in "\"';>|&() "
    return char == "`" and following != "" and following in "\"';>"


def parse(text: str) -> list[Command | str]:
    """Split into commands, keeping "(" and ")" so that subshells can be undone."""
    items: list[Command | str] = []
    command = Command()
    word: str | None = None
    quote = ""
    redirect = ""  # ">" or "<" while waiting for the file name
    quoted = False  # whether any of the current word was in quotes

    def end_word() -> None:
        nonlocal word, redirect, quoted
        if word is None:
            return
        block_edge = word in {"{", "}"} and not quoted
        quoted = False
        if block_edge:  # a script block, as in ForEach-Object { ... }, holds its own commands
            word = None
            end_command()
            return
        if redirect:
            if redirect == ">":
                command.redirects.append(word)
        else:
            word = re.sub(r"^(%|\?|foreach-object|where-object)\{", "", word, flags=re.IGNORECASE)
            if word.startswith("{") and word.count("{") > word.count("}"):
                word = word[1:]
            elif word.endswith("}") and word.count("}") > word.count("{"):
                word = word[:-1]
            command.words.append(word)
        word, redirect = None, ""

    def end_command() -> None:
        nonlocal command, redirect
        end_word()
        if command.words or command.redirects or command.substitutions:
            items.append(command)
        command, redirect = Command(), ""

    index = 0
    while index < len(text):
        char, following = text[index], text[index + 1 : index + 2]
        step = 1
        if quote != "'" and is_escape(char, following, word or ""):
            word = (word or "") + following
            step = 2
        elif quote != "'" and char == "$" and following == "(":
            end = closing_parenthesis(text, index + 2)
            command.substitutions.append(text[index + 2 : end])
            word = (word or "") + text[index : end + 1]
            step = end + 1 - index
        elif quote:
            if char == quote:
                quote = ""
            else:
                word = (word or "") + char
        elif char in "'\"":
            quote, word, quoted = char, word or "", True
        elif char == "#" and word is None:
            newline = text.find("\n", index)
            step = (len(text) if newline < 0 else newline) - index
        elif char in " \t\r":
            end_word()
        elif char == ">" or (char == "&" and following == ">"):
            if word is not None and (word.isdigit() or word == "*"):
                word = None
            end_word()
            step = 2 if char == "&" else 1
            while text[index + step : index + step + 1] in {">", "|"}:
                step += 1
            copies_stream = re.match(r"&(\d|-)", text[index + step :])
            if copies_stream:
                step += 2
            else:
                step += text[index + step : index + step + 1] == "&"
                redirect = ">"
        elif char == "<":
            end_word()
            redirect = "<"
        elif char in ";&|\n":
            end_command()
        elif char in "()":
            end_command()
            items.append(char)
        else:
            word = (word or "") + char
        index += step
    end_command()
    return items


def expand(path: str, state: State, context: Context) -> str:
    known = {"home": context.home, "userprofile": context.home, "pwd": state.cwd}
    known |= dict.fromkeys(("temp", "tmp", "tmpdir"), context.temps[0])

    def value(match: re.Match[str]) -> str:
        if match.group(0) == "~":
            return context.home
        name = next(group for group in match.groups() if group)
        return known.get(name.lower()) or match.group(0)

    if state.cwd is not None:
        path = path.replace("$(pwd)", state.cwd)
    return VARIABLE.sub(value, path)


def is_windows(path: str) -> bool:
    return bool(re.match(r"^[A-Za-z]:", path)) or path.startswith("\\\\")


def absolute(path: str, cwd: str | None) -> str | None:
    """Resolve a path that has no variables left, or None if that needs an unknown folder."""
    if path.startswith("/"):
        path = posixpath.normpath(path)
        drive = re.match(r"^/+([A-Za-z])(/.*)?$", path)  # Git Bash writes C:\x as /c/x
        if not drive:
            return path
        path = f"{drive.group(1)}:{drive.group(2) or '/'}"
    if is_windows(path):
        return ntpath.normpath(path)
    if cwd is None:
        return None
    if is_windows(cwd):
        return ntpath.normpath(ntpath.join(cwd, path))
    return posixpath.normpath(posixpath.join(cwd, path.replace("\\", "/")))


def comparable(path: str) -> str:
    return path.replace("\\", "/").lower().rstrip("/")


def is_outside(target: str, state: State, context: Context) -> bool:
    """True only when the target is known to be outside every allowed place."""
    if target.lower() in NOWHERE or re.match(r"^[A-Za-z]{2,}:", target):  # Env:, HKCU: and so on
        return False
    path = expand(target, state, context)
    unknown = re.search(r"\$|%\w+%", path)
    if unknown:
        # Judge the folder named before the variable, if there is one.
        before = path[: unknown.start()]
        if not before:
            return False
        path = before[: max(before.rfind("/"), before.rfind("\\")) + 1] or "."
    resolved = absolute(path, state.cwd)
    if resolved is None:
        return False
    allowed = (context.root, *context.temps, "/tmp")
    name = comparable(resolved)
    return not any(name == comparable(place) or name.startswith(comparable(place) + "/") for place in allowed)


def parameter_name(word: str) -> str | None:
    if not word.startswith("-") or word.startswith("--"):
        return None
    short = word[1:].lower()
    short = {"lp": "literalpath", "ea": "erroraction", "r": "recurse"}.get(short, short)
    if short == "recurse":
        return short
    if len(short) < 3:
        return None
    return next((name for name in PARAMETERS if name.startswith(short)), None)


@dataclass
class Arguments:
    positionals: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    destinations: list[str] = field(default_factory=list)
    values: dict[str, str] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)


def read_arguments(program: str, words: list[str]) -> Arguments:
    found = Arguments()
    pending = ""  # the option still waiting for its value
    takes_value = OPTIONS_WITH_VALUE.get(program, set())

    def store(option: str, value: str) -> None:
        values = value.split(",") if program in TAKES_LIST else [value]
        values = [item.rstrip(",") for item in values if item.rstrip(",")]
        if option in PATH_PARAMETERS:
            found.paths.extend(values)
        elif option in {"destination", "-t", "--target-directory"}:
            found.destinations.extend(values)
        elif option:
            found.values[option] = value
        else:
            found.positionals.extend(values)

    for word in words:
        name, colon, attached = word.partition(":")
        parameter = parameter_name(name)
        if pending:
            store(pending, word)
            pending = ""
        elif parameter:
            found.flags.append(parameter)
            if parameter not in SWITCH_PARAMETERS:
                if colon and attached:
                    store(parameter, attached)
                else:
                    pending = parameter
        elif program in CMD_PROGRAMS and CMD_SWITCH.match(word):
            found.flags.append(word.lower().replace("//", "/"))
        elif word.startswith("--target-directory="):
            store("--target-directory", word.partition("=")[2])
        elif word.startswith("-") and len(word) > 1:
            found.flags.append(word)
            if word in takes_value:
                pending = word
            elif program in {"cp", "mv", "ln"} and word in {"-t", "--target-directory"}:
                pending = "-t"
        else:
            store("", word)
    return found


def sed_targets(words: list[str]) -> list[str]:
    in_place = False
    has_script = False
    files: list[str] = []
    skip = False
    for word in words:
        if skip:
            skip = False
        elif word.startswith("--in-place") or re.match(r"^-[nErsz]*i", word):
            in_place = True
        elif word in {"-e", "-f", "--expression", "--file"}:
            has_script = skip = True
        elif not word.startswith("-"):
            files.append(word)
    if not in_place:
        return []
    return files if has_script else files[1:]


def changed_paths(program: str, words: list[str]) -> list[str]:
    """List what a file command would delete, move or write."""
    if program == "sed":
        return sed_targets(words)
    if program not in EVERY_PATH | FIRST_PATH | COPIERS:
        return []
    found = read_arguments(program, words)
    if program in COPIERS:
        sources = found.paths + found.positionals
        if not sources:
            return []
        if program in {"xcopy", "robocopy"}:
            destinations = found.positionals[1:2] or ["."]
        elif found.destinations:
            destinations = found.destinations
        else:
            destinations = found.positionals[-1:] if len(sources) > 1 else ["."]
        moves = program == "robocopy" and {"/move", "/mov"} & set(found.flags)
        return destinations + (found.positionals[:1] if moves else [])
    if program in FIRST_PATH:
        if program == "icacls" and not ICACLS_CHANGES & {flag.partition(":")[0] for flag in found.flags}:
            return []
        targets = found.paths or found.positionals[:1]
        if program in {"new-item", "ni"} and "name" in found.values:
            return [f"{folder}/{found.values['name']}" for folder in targets or ["."]]
        return targets
    return found.paths + found.positionals + found.destinations


def is_recursive(program: str, words: list[str]) -> bool:
    for word in words:
        if parameter_name(word.partition(":")[0]) == "recurse" or word == "--recursive":
            return True
        if program in CMD_PROGRAMS and word.lower() in {"/s", "//s"}:
            return True
        if program == "rm" and re.match(r"^-[rRfivdI]*[rR][rRfivdI]*$", word):
            return True
    return False


def check_files(program: str, args: list[str], state: State, context: Context) -> set[str]:
    targets = changed_paths(program, args)
    found: set[str] = set()
    if any(is_outside(target, state, context) for target in targets):
        found.add("deny")
    unread = (expand(target, state, context).startswith(("$", "%")) for target in targets if target != "$null")
    if program in DELETERS and is_recursive(program, args) and any(unread):
        found.add("ask")
    return found


def change_folder(program: str, args: list[str], state: State, context: Context) -> None:
    if program in RETURN_FOLDER:
        state.cwd = state.folders.pop() if state.folders else state.cwd
        return
    targets = [arg for arg in args if arg == "-" or not (arg.startswith("-") or arg.lower() == "/d")]
    target = targets[0] if targets else context.home
    if program in {"pushd", "push-location"}:
        state.folders.append(state.cwd)
    if target == "-":
        state.cwd = None
        return
    path = expand(target, state, context)
    state.cwd = None if "$" in path else absolute(path, state.cwd)


def check_git(args: list[str], state: State, context: Context) -> set[str]:
    folder = state.cwd
    others: list[str] = []
    while args and args[0].startswith("-"):
        option, equals, value = args[0].partition("=")
        used = 1
        if option in {"-C", "-c", "--git-dir", "--work-tree", "--namespace"} and not equals:
            value, used = "".join(args[1:2]), 2
        if option == "-C":
            path = expand(value, state, context)
            folder = None if "$" in path else absolute(path, folder)
        elif option in {"--git-dir", "--work-tree"}:
            others.append(value)
        args = args[used:]
    if not args or args[0] not in GIT_CHANGES or args[:2] in (["stash", "list"], ["stash", "show"]):
        return set()
    there = replace(state, cwd=folder)
    places = others + ([folder] if folder else [])
    return {"deny"} if any(is_outside(place, there, context) for place in places) else set()


def read_uv(args: list[str]) -> tuple[list[str], dict[str, str], list[str]]:
    """Split into subcommands and their arguments, options, and the program `uv run` starts."""
    positionals: list[str] = []
    options: dict[str, str] = {}
    index = 0
    while index < len(args):
        word = args[index]
        if word.startswith("-") and len(word) > 1:
            name, equals, value = word.partition("=")
            if not equals and name in UV_OPTIONS_WITH_VALUE:
                index += 1
                value = "".join(args[index : index + 1])
            options[name] = value
        elif positionals == ["run"]:
            return positionals, options, args[index:]
        else:
            positionals.append(word)
        index += 1
    return positionals, options, []


def looks_like_path(value: str) -> bool:
    return bool(re.search(r"[\\/~$]", value))


def check_uv(args: list[str], inline: str | None, state: State, context: Context) -> set[str]:
    positionals, options, _ = read_uv(args)
    if not positionals or {"--help", "-h", "--version", "-V"} & options.keys():
        return set()
    command, rest = positionals[0], positionals[1:]
    is_pip = command == "pip"
    if not (command in UV_CHANGES or (is_pip and rest and rest[0] in UV_PIP_CHANGES)):
        return set()

    base = replace(state)
    if "--directory" in options:
        base.cwd = absolute(expand(options["--directory"], state, context), state.cwd)
    project = replace(base)
    if "--project" in options:
        project.cwd = absolute(expand(options["--project"], base, context), base.cwd)

    targets = [(options[name], state) for name in ("--directory",) if name in options]
    targets += [(options[name], base) for name in ("--project",) if name in options]
    if is_pip:
        if "--system" in options:
            return {"deny"}
        targets += [(options[name], base) for name in ("--target", "-t", "--prefix") if name in options]
        pythons = [options[name] for name in ("--python", "-p") if name in options]
        targets += [(python, base) for python in pythons if looks_like_path(python)]

    if command == "venv" and rest:
        targets.append((rest[0], base))
    else:
        environment = state.uv_environment if inline is None else inline
        targets.append((environment or ".venv", project))
    return {"deny"} if any(is_outside(target, where, context) for target, where in targets) else set()


def set_variables(words: list[str], state: State) -> bool:
    """Follow the statements that set or remove uv's variable for later commands."""
    first = words[0].lower()
    assignment = UV_ASSIGNMENT.match(words[0])
    if assignment:
        value = assignment.group(1)
        state.uv_environment = value if value is not None else "".join(words[1:]).removeprefix("=")
        return True
    if first in {"export", "declare", "set"}:
        for word in words[1:]:
            if word.startswith(f"{UV_VARIABLE}="):
                state.uv_environment = word.partition("=")[2]
        return True
    removes = first == "unset" and UV_VARIABLE in words
    removes |= first in {"remove-item", "ri", "rm"} and any(
        re.fullmatch(rf"env:\\?{UV_VARIABLE}", word, re.IGNORECASE) for word in words
    )
    if removes:
        state.uv_environment = None
    return removes


def shell_script(program: str, args: list[str]) -> str | None:
    for index, arg in enumerate(args):
        if arg.lower() in SHELL_FLAGS:
            rest = args[index + 1 :]
            if program not in {"cmd", "powershell", "pwsh"} or len(rest) == 1:
                return "".join(rest[:1])
            return " ".join(f'"{word}"' if " " in word else word for word in rest)
    return None


def program_name(word: str) -> str:
    return re.split(r"[\\/]", word)[-1].lower().removesuffix(".exe")


def check_command(words: list[str], state: State, context: Context, strip: Strip) -> set[str]:
    if not words or set_variables(words, state):
        return set()
    rest = strip(words)
    inline = None
    for word in words[: len(words) - len(rest)]:
        if word.startswith(f"{UV_VARIABLE}="):
            inline = word.partition("=")[2]
    if not rest:  # an assignment on its own lasts for the rest of the command
        state.uv_environment = state.uv_environment if inline is None else inline
        return set()

    program, args = program_name(rest[0]), rest[1:]
    if re.fullmatch(r"(python|py)[\d.]*w?", program) and "-m" in args:
        module = args[args.index("-m") + 1 :]
        if module[:1] == ["uv"]:
            program, args = "uv", module[1:]
    if program in CHANGE_FOLDER | RETURN_FOLDER:
        change_folder(program, args, state, context)
        return set()
    if program in {"bash", "sh", "zsh", "cmd", "powershell", "pwsh", "eval"}:
        script = " ".join(args) if program == "eval" else shell_script(program, args)
        inner = replace(state, folders=[])
        if inline is not None:
            inner.uv_environment = inline
        return check_script(script, inner, context, strip) if script else set()
    if program == "git":
        return check_git(args, state, context)
    if program == "uv":
        found = check_uv(args, inline, state, context)
        positionals, _, started = read_uv(args)
        if positionals[:1] == ["run"]:
            found |= check_command(started, replace(state, folders=[]), context, strip)
        return found
    return check_files(program, args, state, context)


def check_script(script: str, state: State, context: Context, strip: Strip) -> set[str]:
    found: set[str] = set()
    saved: list[State] = []
    for item in parse(script):
        if item == "(":
            saved.append(replace(state, folders=list(state.folders)))
        elif item == ")":
            state = saved.pop() if saved else state
        elif isinstance(item, Command):
            if any(is_outside(target, state, context) for target in item.redirects):
                found.add("deny")
            for substitution in item.substitutions:
                found |= check_script(substitution, replace(state, folders=[]), context, strip)
            found |= check_command(item.words, state, context, strip)
    return found


def check(command: str, context: Context, strip: Strip) -> str | None:
    """Return "deny", "ask" or None. Text blocks must already have been removed."""
    state = State(cwd=context.cwd, uv_environment=context.environ.get(UV_VARIABLE))
    found = check_script(command, state, context, strip)
    return "deny" if "deny" in found else "ask" if "ask" in found else None
