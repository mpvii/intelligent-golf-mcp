"""The Windows Credential Manager backend.

The marshalling is exercised against a fake API on every platform; the round
trip at the end runs only on Windows, which is where CI proves the ctypes
structs match what ``advapi32`` expects.
"""

from __future__ import annotations

import ctypes
import json
import platform
import uuid

import pytest

from intelligent_golf_mcp import store
from intelligent_golf_mcp.store import windows


class FakeApi:
    """Stands in for advapi32, keeping one dict of target -> payload."""

    def __init__(self) -> None:
        self.entries: dict[str, tuple[str, bytes]] = {}
        self.written: list[tuple[str, str, bytes]] = []

    def read(self, target: str) -> bytes | None:
        entry = self.entries.get(target)
        return None if entry is None else entry[1]

    def write(self, target: str, account: str, payload: bytes) -> None:
        self.written.append((target, account, payload))
        self.entries[target] = (account, payload)

    def delete(self, target: str) -> bool:
        return self.entries.pop(target, None) is not None


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(windows, "_api", lambda: fake)
    return fake


def test_credential_struct_matches_wincred_h():
    """CREDENTIALW's layout, as the 64-bit advapi32 expects it."""
    offsets = {
        name: getattr(windows._CREDENTIALW, name).offset
        for name, *_ in windows._CREDENTIALW._fields_
    }
    assert offsets == {
        "Flags": 0,
        "Type": 4,
        "TargetName": 8,
        "Comment": 16,
        "LastWritten": 24,
        "CredentialBlobSize": 32,
        "CredentialBlob": 40,
        "Persist": 48,
        "AttributeCount": 52,
        "Attributes": 56,
        "TargetAlias": 64,
        "UserName": 72,
    }
    assert ctypes.sizeof(windows._CREDENTIALW) == 80


def test_target_name_is_service_and_club():
    assert windows._target("club.example") == f"{store.SERVICE}/club.example"


def test_load_blob_returns_none_when_absent(api):
    assert windows.load_blob("club.example") is None


def test_save_then_load_round_trip(api):
    blob = {"cookies": [{"name": "PHPSESSID", "value": "x"}], "club_host": "club.example"}
    windows.save_blob("club.example", blob)

    target, account, payload = api.written[0]
    assert target == f"{store.SERVICE}/club.example"
    assert account == "club.example"
    assert json.loads(payload.decode("utf-8")) == blob
    assert windows.load_blob("club.example") == blob


def test_a_corrupt_entry_reads_as_absent(api):
    api.entries[windows._target("club.example")] = ("club.example", b"not json")
    assert windows.load_blob("club.example") is None


def test_an_oversized_session_raises_rather_than_truncating(api):
    big = {"cookies": [{"name": "x", "value": "y" * windows.MAX_BLOB}]}
    with pytest.raises(store.StoreError, match="stop at"):
        windows.save_blob("club.example", big)
    assert api.entries == {}


def test_delete_reports_whether_something_was_removed(api):
    windows.save_blob("club.example", {"cookies": []})
    assert windows.delete_blob("club.example") is True
    assert windows.delete_blob("club.example") is False


@pytest.mark.skipif(platform.system() != "Windows", reason="needs the real vault")
def test_round_trip_against_the_real_credential_manager():
    account = f"pytest-{uuid.uuid4().hex}.intelligentgolf.co.uk"
    blob = {"cookies": [{"name": "PHPSESSID", "value": "x"}], "club_host": account}
    try:
        windows.save_blob(account, blob)
        assert windows.load_blob(account) == blob
        assert windows.delete_blob(account) is True
        assert windows.load_blob(account) is None
        assert windows.delete_blob(account) is False
    finally:
        windows.delete_blob(account)
