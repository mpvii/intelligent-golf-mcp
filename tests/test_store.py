from __future__ import annotations

import json
import platform

import pytest

from intelligent_golf_mcp import store
from intelligent_golf_mcp.store import macos


def _completed(returncode=0, stdout="", stderr=""):
    return macos.subprocess.CompletedProcess([], returncode, stdout, stderr)


# --------------------------------------------------------------------------- #
# the platform facade
# --------------------------------------------------------------------------- #


def test_backend_follows_the_platform(monkeypatch):
    monkeypatch.setattr(store.platform, "system", lambda: "Darwin")
    assert store._backend() is macos
    assert store.backend_name() == "Keychain"

    windows = pytest.importorskip("intelligent_golf_mcp.store.windows")
    monkeypatch.setattr(store.platform, "system", lambda: "Windows")
    assert store._backend() is windows
    assert store.backend_name() == "Credential Manager"


def test_an_unsupported_platform_says_so_and_writes_nothing(monkeypatch):
    monkeypatch.setattr(store.platform, "system", lambda: "Linux")
    assert store.supported() is False
    assert "Linux" in store.backend_name()
    with pytest.raises(store.StoreError, match="no credential store on Linux"):
        store.load_blob("club.example")


def test_supported_covers_both_backends():
    assert store.supported() == (platform.system() in ("Darwin", "Windows"))


# --------------------------------------------------------------------------- #
# macOS: the `security` binary
# --------------------------------------------------------------------------- #


def test_load_blob_returns_none_when_absent(monkeypatch):
    monkeypatch.setattr(macos, "_run", lambda args, stdin=None: _completed(44))
    assert macos.load_blob("club.example") is None


def test_load_blob_parses_json(monkeypatch):
    blob = {"cookies": [{"name": "PHPSESSID", "value": "x"}], "club_host": "club.example"}
    monkeypatch.setattr(macos, "_run", lambda args, stdin=None: _completed(0, json.dumps(blob)))
    assert macos.load_blob("club.example") == blob


def test_save_blob_passes_the_account_and_payload(monkeypatch):
    seen: list[list[str]] = []
    monkeypatch.setattr(
        macos, "_run", lambda args, stdin=None: seen.append(args) or _completed(0)
    )
    macos.save_blob("club.example", {"cookies": [], "club_host": "club.example"})

    args = seen[0]
    assert args[0] == "add-generic-password"
    assert "-U" in args
    assert args[args.index("-a") + 1] == "club.example"
    assert args[args.index("-s") + 1] == store.SERVICE
    assert json.loads(args[args.index("-w") + 1])["club_host"] == "club.example"


def test_save_blob_raises_on_a_failed_write(monkeypatch):
    monkeypatch.setattr(macos, "_run", lambda args, stdin=None: _completed(1, "", "denied"))
    with pytest.raises(store.StoreError, match="denied"):
        macos.save_blob("club.example", {"cookies": []})


def test_delete_reports_whether_something_was_removed(monkeypatch):
    monkeypatch.setattr(macos, "_run", lambda args, stdin=None: _completed(0))
    assert macos.delete_blob("club.example") is True
    monkeypatch.setattr(macos, "_run", lambda args, stdin=None: _completed(44))
    assert macos.delete_blob("club.example") is False


# --------------------------------------------------------------------------- #
# the stored session shape (shared by both backends)
# --------------------------------------------------------------------------- #


def test_stored_session_round_trip():
    blob = {
        "cookies": [{"name": "PHPSESSID", "value": "x", "domain": "club.example"}],
        "club_host": "club.example",
        "saved_at": "2026-01-01T00:00:00+00:00",
        "profile_hint": {"name": "Alex Golfer"},
    }
    session = store.StoredSession.from_blob(blob)
    assert session.cookie_jar() == {"PHPSESSID": "x"}
    assert session.profile_hint == {"name": "Alex Golfer"}
