"""Where the club session lives: the operating system's own secret store.

The session is a small JSON blob (cookies, a timestamp, the club host, a name
hint) and those cookies are bearer credentials, so they belong in the OS
credential vault rather than a plain file:

* **macOS** — Keychain, one generic password per club, through ``security``.
* **Windows** — Credential Manager, one generic credential per club, through
  ``advapi32`` via ``ctypes`` (no third-party package).

Each backend implements the same three functions (``load_blob``, ``save_blob``,
``delete_blob``) plus ``supported()``, so nothing above this module knows which
platform it is running on. A platform with neither raises ``StoreError`` rather
than quietly writing cookies to disk.
"""

from __future__ import annotations

import platform
from dataclasses import dataclass

SERVICE = "intelligent-golf-mcp"


class StoreError(RuntimeError):
    """The platform credential store could not be read or written."""


def backend_name() -> str:
    """The secret store this machine uses, for messages."""
    return {"Darwin": "Keychain", "Windows": "Credential Manager"}.get(
        platform.system(), f"none on {platform.system()}"
    )


def _backend():
    """Import the backend for this platform lazily, so the others stay unloaded."""
    system = platform.system()
    if system == "Darwin":
        from . import macos

        return macos
    if system == "Windows":
        from . import windows

        return windows
    raise StoreError(
        f"no credential store on {system}: this server supports macOS (Keychain) "
        "and Windows (Credential Manager) only"
    )


def supported() -> bool:
    """Whether this platform has a secret store we can use."""
    return platform.system() in ("Darwin", "Windows")


def load_blob(account: str) -> dict | None:
    """Return the stored session dict for ``account``, or ``None``."""
    return _backend().load_blob(account)


def save_blob(account: str, blob: dict) -> None:
    """Store ``blob`` for ``account``, replacing any existing entry."""
    _backend().save_blob(account, blob)


def delete_blob(account: str) -> bool:
    """Delete the stored session. Returns ``True`` if an item was removed."""
    return _backend().delete_blob(account)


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
