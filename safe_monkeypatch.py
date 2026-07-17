"""
safe_monkeypatch.py — surgical, idempotent edits to a live Python file.

The problem this solves: you have a running script (a daemon, a cron job,
a systemd service, a scanner loop) and you want to bolt on one feature —
an import at the top, a hook inserted before a specific line — without
ripping the file open and re-formatting it, and without breaking the
service if the patch has already been applied.

The design:

- **Backup-required.** If a `.bak` next to the target is missing, refuse
  to run. That's your rollback path; if it doesn't exist, we're not
  touching the live file.
- **Idempotent.** Each injection carries an `already_marker` string. If
  the target file already contains that marker, that injection is a
  no-op. Running the patcher twice is safe.
- **Anchor-based.** Each injection specifies where to go via a plain
  substring (or list of substrings) that must appear on the target line.
  No regex, no line numbers, no AST rewriting — cheap, obvious, easy to
  audit.
- **All-or-nothing.** If any injection cannot find its anchor, we stop
  before writing. The file only gets updated when every injection
  either applied cleanly or was skipped by the idempotency check.
- **Prints rollback.** At the end, it prints the exact `cp` command to
  restore from the backup. No cleverness, no hidden git operations.

None of that is exciting on its own. Together it's what you actually
want when the file you're modifying is running in production.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Literal


InjectionKind = Literal["top", "before"]


@dataclass
class Injection:
    """A single edit to apply to a target file.

    kind:
        "top" prepends `block` at the very start of the file.
        "before" inserts `block` immediately before the first line that
        contains all substrings in `anchor` (order-agnostic).

    anchor:
        Substrings to look for on a single line. Ignored when kind="top".
        All must appear on the same line, in any order.

    block:
        The lines to inject, each ending in "\\n" already, matching the
        style of the surrounding code.

    already_marker:
        A substring that will only appear once this injection has been
        applied. If it's already found anywhere in the file, this
        injection is skipped and the file is untouched by this step.

    name:
        Short label for logs.
    """

    kind: InjectionKind
    block: list[str]
    already_marker: str
    name: str
    anchor: tuple[str, ...] = ()

    def is_already_applied(self, lines: list[str]) -> bool:
        return any(self.already_marker in line for line in lines)


def _find_anchor(lines: list[str], anchor: tuple[str, ...], start: int = 0) -> int | None:
    """Return the index of the first line containing every substring in
    `anchor`, or None."""
    if not anchor:
        return None
    for i in range(start, len(lines)):
        if all(sub in lines[i] for sub in anchor):
            return i
    return None


def apply_patches(
    target_file: str,
    injections: list[Injection],
    backup_suffix: str = ".bak",
    dry_run: bool = False,
) -> int:
    """Apply a list of injections to `target_file`.

    Returns the number of injections that were actually applied
    (skipping any that were already present).

    Raises FileNotFoundError if the target or backup is missing.
    Raises ValueError if an injection cannot find its anchor.
    """
    if not os.path.exists(target_file):
        raise FileNotFoundError(f"target file not found: {target_file}")

    backup = target_file + backup_suffix
    if not os.path.exists(backup):
        raise FileNotFoundError(
            f"no backup at {backup}. "
            f"Create one first:  cp {target_file} {backup}"
        )

    with open(target_file, "r") as f:
        lines = f.readlines()

    n_applied = 0
    for inj in injections:
        if inj.is_already_applied(lines):
            print(f"  [skip] {inj.name}: already applied")
            continue

        if inj.kind == "top":
            lines = list(inj.block) + lines
            print(f"  [ok]   {inj.name}: prepended {len(inj.block)} lines")
            n_applied += 1
        elif inj.kind == "before":
            idx = _find_anchor(lines, inj.anchor)
            if idx is None:
                raise ValueError(
                    f"could not find anchor for injection {inj.name!r}: "
                    f"looking for a single line containing all of {inj.anchor!r}"
                )
            lines = lines[:idx] + list(inj.block) + lines[idx:]
            print(f"  [ok]   {inj.name}: inserted {len(inj.block)} lines before line {idx + 1}")
            n_applied += 1
        else:
            raise ValueError(f"unknown injection kind: {inj.kind!r}")

    if dry_run:
        print(f"  [dry-run] would apply {n_applied} injection(s); no file written")
        return n_applied

    if n_applied > 0:
        with open(target_file, "w") as f:
            f.writelines(lines)
        print(f"\nApplied {n_applied} injection(s) to {target_file}")
    else:
        print(f"\nNothing to do — {target_file} was already fully patched")

    print(f"Rollback:  cp {backup} {target_file}")
    return n_applied


def _cli() -> None:
    """Simple CLI entry point.  Real projects usually import `apply_patches`
    directly rather than shelling out."""
    if len(sys.argv) < 2:
        print("Usage: python safe_monkeypatch.py <target_file>")
        sys.exit(1)
    target = sys.argv[1]
    # Empty injection list — no-op unless you edit this file to add some.
    apply_patches(target, [])


if __name__ == "__main__":
    _cli()
