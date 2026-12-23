# safe-monkeypatch

A tiny, dependency-free helper for making surgical edits to a live Python file — an import at the top, a hook inserted before a specific line — without ripping the file open, without breaking on re-run, and without ever writing when the change is already applied or the anchor is missing.

Standard library only. Python 3.10+.

## When to use this

You have a script running as a systemd service, a cron job, a paper-trading daemon, a scanner loop, and you want to add one feature to it without:

- rewriting the file from scratch (you'll break something),
- pulling in a proper migration framework (overkill),
- using `sed` (no idempotency, no anchor validation, no rollback path).

`safe_monkeypatch` gives you a small, obvious primitive: describe your edit as an `Injection`, hand it to `apply_patches`, and get back a file that is either fully patched or completely untouched.

## What it guarantees

- **Backup-required.** If `target_file + ".bak"` does not exist, `apply_patches` refuses to run. That's your rollback path; if it's missing, we're not touching the live file.
- **Idempotent.** Each injection carries an `already_marker` string. If that string is already in the file, the injection is skipped. Running the patcher twice is safe.
- **Anchor-based, not line-number-based.** Each `kind="before"` injection specifies where to go via a tuple of substrings that must all appear on the same line. If the anchor is missing, we raise before writing.
- **All-or-nothing.** If any injection cannot find its anchor, we stop before touching the file. Either every injection applies (or is skipped) cleanly, or the file is unchanged.
- **Prints the rollback command.** At the end you get the exact `cp` command to restore. No hidden git operations, no cleverness.

## Install

```bash
git clone https://github.com/Randalfs/safe-monkeypatch.git
cd safe-monkeypatch
python example.py
```

The example creates a fake "live" file in `./_scratch/`, backs it up, applies two injections, then runs the patcher a second time to prove idempotency.

## Use it

```python
from safe_monkeypatch import Injection, apply_patches

top_import = Injection(
    kind="top",
    name="brain_import",
    block=[
        "try:\n",
        "    from brain import explain\n",
        "    BRAIN_ENABLED = True\n",
        "except Exception:\n",
        "    BRAIN_ENABLED = False\n",
        "\n",
    ],
    already_marker="BRAIN_ENABLED",
)

alert_hook = Injection(
    kind="before",
    name="brain_alert_hook",
    anchor=("print", "msg"),
    block=[
        "    # Brain hook — installed by patcher\n",
        "    if BRAIN_ENABLED:\n",
        "        try:\n",
        "            extra = explain(alert)\n",
        "            if extra:\n",
        "                msg += \"\\n\" + extra\n",
        "        except Exception:\n",
        "            pass\n",
    ],
    already_marker="Brain hook — installed by patcher",
)

# One prerequisite: cp live_module.py live_module.py.bak
apply_patches("live_module.py", [top_import, alert_hook])
```

## Injection shape

```python
Injection(
    kind:            "top" | "before",
    block:           list[str],           # each line ends in "\n"
    already_marker:  str,                 # any substring unique to this patch; it must be in `block`
    name:            str,                 # short label for logs
    anchor:          tuple[str, ...] = (), # required for kind="before"
)
```

- `kind="top"` prepends `block` at the very start of the file. Useful for imports and module-level flags.
- `kind="before"` walks the file looking for the first line where **every** substring in `anchor` appears (order-agnostic). Inserts `block` immediately before that line.

## Why not `patch`, `git apply`, or `sed`?

- **`patch` / `git apply` diffs** are line-number sensitive and get grumpy the moment the target file has drifted even slightly. This tool matches on substrings on the target line — it survives whitespace changes, minor reformatting, and unrelated edits above the anchor.
- **`sed`** has no backup enforcement, no idempotency check, no anchor validation, and no rollback affordance. The whole point of this module is those four things.
- **AST rewriting** (via `libcst` or similar) is the right tool for a real refactoring pipeline, not for adding one hook to one function. This tool is deliberately dumb: text in, text out, obvious to audit.

## Design notes

- **Anchors are substrings, not regex.** Regex is powerful and easy to misuse; substrings are the smallest unit that reliably survives normal editing. If you need regex, wrap the anchor check yourself and pass a custom `Injection` subclass — the internals are ten lines.
- **`already_marker` is a substring anywhere in the file.** Pick something unique enough that no unrelated code would ever contain it. A comment like `"# installed by patcher: brain_alert_hook"` is a good pattern.
- **All-or-nothing writes.** The file is only written after every injection has been resolved. If injection #3 raises because its anchor is missing, injection #1 and #2 never touch the file.
- **`dry_run=True`** returns the count of injections that would apply without writing anything. Useful in CI as a "would this patch still apply?" smoke test on a fresh checkout of the target repo.
- **No thread safety, no concurrency.** If your target service writes to the file (log-rotate scripts, other patchers), stop that service before running this.

## Limits

- One file at a time. If you need cross-file coordinated edits, wrap `apply_patches` in your own transaction layer.
- No syntax validation. Whatever you inject is what gets written. Test the result before restarting the service.
- No comment/docstring awareness. If your anchor substring appears inside a docstring or a string literal before it appears in real code, the wrong line gets patched. Pick anchors that are unique enough to avoid this.

## License

MIT — see `LICENSE`.

