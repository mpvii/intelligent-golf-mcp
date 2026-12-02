"""macOS Keychain storage for the club session.

The session is a small JSON blob (cookies, a timestamp, the club host). It is
stored as a generic password under one service name and one account per club, so
sessions for different clubs can coexist on one machine.

Only the macOS ``security`` binary is used; no third-party keyring library. The
blob contains session cookies, which are bearer credentials: treat the Keychain
item like a password.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass

SERVICE = "intelligent-golf-mcp"


class KeychainError(RuntimeError):
    """The Keychain could not be read or written."""


def supported() -> bool:
    return os.uname().sysname == "Darwin"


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
    if not supported():
        raise KeychainError("the Keychain is only available on macOS")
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
    if not supported():
        raise KeychainError("the Keychain is only available on macOS")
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
        raise KeychainError(proc.stderr.strip() or "could not write to the Keychain")


def delete_blob(account: str) -> bool:
    """Delete the stored session. Returns ``True`` if an item was removed."""
    if not supported():
        raise KeychainError("the Keychain is only available on macOS")
    proc = _run(["delete-generic-password", "-s", SERVICE, "-a", account])
    return proc.returncode == 0


@dataclass(frozen=True)
class StoredSession:
    cookies: list[dict]
    club_host: str
    saved_at: str | None = None
    profile_hint: dict | None = None

    @classmethod
    def from_blob(cls, blob: dict) -> StoredSession:
        return cls(
            cookies=blob.get("cookies") or [],
            club_host=blob.get("club_host") or "",
            saved_at=blob.get("saved_at"),
            profile_hint=blob.get("profile_hint"),
        )

    def cookie_jar(self) -> dict[str, str]:
        return {c["name"]: c["value"] for c in self.cookies if c.get("name")}
