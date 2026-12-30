"""Move finished files into place so that an older file is never missing."""

import os
import shutil
from pathlib import Path

from fix_or_bin.console import print_error, reason


def publish(moves: list[tuple[Path, Path]]) -> None:
    """Rename every (temporary, final) pair, or put back what was there before.

    The older file is copied aside, not moved, so it is still there if the process is killed.
    """
    backups: list[Path] = []
    started: list[tuple[Path, Path | None]] = []
    try:
        for temporary, final in moves:
            if final.is_dir():
                raise IsADirectoryError(f"{final.name} is a folder")
            backup = None
            if final.exists():
                backup = final.with_name(final.name + ".previous")
                backups.append(backup)
                shutil.copy2(final, backup)
            # Noted before the rename, so that an interruption just after it is still undone.
            started.append((final, backup))
            os.replace(temporary, final)
    except BaseException:
        not_restored = _roll_back(started)
        for backup in backups:
            if backup not in not_restored:
                discard(backup)
        raise
    for backup in backups:
        discard(backup)


def discard(path: Path, note: str = "") -> None:
    """Delete a file that is no longer needed. A failure is only a warning, so it never hides another error."""
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        print_error(f"Warning: could not delete {path.name} ({reason(error)}).{note}")


def _roll_back(started: list[tuple[Path, Path | None]]) -> set[Path]:
    """Return the older copies that could not be put back, which must not be deleted."""
    not_restored: set[Path] = set()
    for final, backup in reversed(started):
        try:
            if backup is None:
                final.unlink(missing_ok=True)
            else:
                os.replace(backup, final)
        except OSError as error:
            kept = ""
            if backup is not None:
                not_restored.add(backup)
                kept = f" The older file is saved as {backup.name}."
            print_error(f"Warning: could not undo the change to {final.name} ({reason(error)}).{kept}")
    return not_restored
