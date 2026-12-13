"""macOS Keychain backend.

One generic password under one service name and one account per club, so
sessions for different clubs can coexist on one machine. Only the ``security``
binary that ships with macOS is used — no third-party keyring library — and the
value goes into ``security``'s own argument vector, never through a shell.
"""

from __future__ import annotations

import json
import subprocess

from . import SERVICE, StoreError


def supported() -> bool:
    return True  # this module is only imported on Darwin


def _run(args: list[str], *, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["security", *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def load_blob(account: str) -> dict | None:
    """Return the stored session dict for ``account``, or ``None``."""
    proc = _run(["find-generic-password", "-s", SERVICE, "-a", account, "-w"])
    if proc.returncode != 0:
        # -w exits 44 (errSecItemNotFound) when the item is absent.
        return None
    raw = proc.stdout.strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def save_blob(account: str, blob: dict) -> None:
    # -U updates an existing item. The value goes to `security`'s argument
    # vector, not our own logs, and is never printed.
    proc = _run(
        [
            "add-generic-password",
            "-U",
            "-s",
            SERVICE,
            "-a",
            account,
            "-l",
            f"Intelligent Golf session ({account})",
            "-w",
            json.dumps(blob, separators=(",", ":")),
        ]
    )
    if proc.returncode != 0:
        raise StoreError(proc.stderr.strip() or "could not write to the Keychain")


def delete_blob(account: str) -> bool:
    """Delete the stored session. Returns ``True`` if an item was removed."""
    proc = _run(["delete-generic-password", "-s", SERVICE, "-a", account])
    return proc.returncode == 0
