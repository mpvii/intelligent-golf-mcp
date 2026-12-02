from __future__ import annotations

import json

from intelligent_golf_mcp import keychain


def _completed(returncode=0, stdout="", stderr=""):
    return keychain.subprocess.CompletedProcess([], returncode, stdout, stderr)


def test_load_blob_returns_none_when_absent(monkeypatch):
    monkeypatch.setattr(keychain, "supported", lambda: True)
    monkeypatch.setattr(keychain, "_run", lambda args, stdin=None: _completed(44))
    assert keychain.load_blob("club.example") is None


def test_load_blob_parses_json(monkeypatch):
    blob = {"cookies": [{"name": "PHPSESSID", "value": "x"}], "club_host": "club.example"}
    monkeypatch.setattr(keychain, "supported", lambda: True)
    monkeypatch.setattr(
        keychain, "_run", lambda args, stdin=None: _completed(0, json.dumps(blob))
    )
    assert keychain.load_blob("club.example") == blob


def test_save_blob_passes_the_account_and_payload(monkeypatch):
    seen: list[list[str]] = []
    monkeypatch.setattr(keychain, "supported", lambda: True)
    monkeypatch.setattr(
        keychain, "_run", lambda args, stdin=None: seen.append(args) or _completed(0)
    )
    keychain.save_blob("club.example", {"cookies": [], "club_host": "club.example"})

    args = seen[0]
    assert args[0] == "add-generic-password"
    assert "-U" in args
    assert args[args.index("-a") + 1] == "club.example"
    assert args[args.index("-s") + 1] == keychain.SERVICE
    assert json.loads(args[args.index("-w") + 1])["club_host"] == "club.example"


def test_delete_reports_whether_something_was_removed(monkeypatch):
    monkeypatch.setattr(keychain, "supported", lambda: True)
    monkeypatch.setattr(keychain, "_run", lambda args, stdin=None: _completed(0))
    assert keychain.delete_blob("club.example") is True
    monkeypatch.setattr(keychain, "_run", lambda args, stdin=None: _completed(44))
    assert keychain.delete_blob("club.example") is False


def test_stored_session_round_trip():
    blob = {
        "cookies": [{"name": "PHPSESSID", "value": "x", "domain": "club.example"}],
        "club_host": "club.example",
        "saved_at": "2026-01-01T00:00:00+00:00",
        "profile_hint": {"name": "Alex Golfer"},
    }
    session = keychain.StoredSession.from_blob(blob)
    assert session.cookie_jar() == {"PHPSESSID": "x"}
    assert session.profile_hint == {"name": "Alex Golfer"}
