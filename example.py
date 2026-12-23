"""
example.py — end-to-end demo of safe_monkeypatch.

Sets up a fake "live" file (a tiny module with a `send_alert()` function),
takes a backup, and applies two idempotent injections:
  1. Add a `try/except` import block at the top so the module optionally
     picks up a companion "brain" module.
  2. Insert a hook inside `send_alert()` just before the final print.

Then runs the patcher a second time to prove the idempotency check works.

Run:
    python example.py

Nothing on your real filesystem is touched outside `./_scratch/`.
"""
from __future__ import annotations

import os
import shutil

from safe_monkeypatch import Injection, apply_patches


SCRATCH = "./_scratch"
TARGET = f"{SCRATCH}/live_module.py"
BACKUP = TARGET + ".bak"

ORIGINAL = '''"""live_module.py — a pretend service loop."""


def send_alert(alert):
    msg = f"ALERT: {alert}"
    print(msg)
'''


# ---------------------------------------------------------------------------
# Fresh scratch dir + backup
# ---------------------------------------------------------------------------
if os.path.isdir(SCRATCH):
    shutil.rmtree(SCRATCH)
os.makedirs(SCRATCH)

with open(TARGET, "w") as f:
    f.write(ORIGINAL)
shutil.copy2(TARGET, BACKUP)


# ---------------------------------------------------------------------------
# Two injections
# ---------------------------------------------------------------------------
top_import = Injection(
    kind="top",
    name="brain_import",
    block=[
        "# Optional brain module — installed by patcher\n",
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
        '    if BRAIN_ENABLED:\n',
        '        try:\n',
        '            extra = explain(alert)\n',
        '            if extra:\n',
        '                msg += "\\n" + extra\n',
        '        except Exception:\n',
        '            pass\n',
    ],
    already_marker="Brain hook — installed by patcher",
)


# ---------------------------------------------------------------------------
# First pass — applies both
# ---------------------------------------------------------------------------
print("=" * 60)
print("FIRST PASS")
print("=" * 60)
apply_patches(TARGET, [top_import, alert_hook])

print("\nResulting file:")
print("-" * 60)
print(open(TARGET).read())
print("-" * 60)


# ---------------------------------------------------------------------------
# Second pass — should skip both
# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
print("SECOND PASS (idempotency check)")
print("=" * 60)
apply_patches(TARGET, [top_import, alert_hook])
