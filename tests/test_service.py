from __future__ import annotations

from datetime import date

import pytest

from intelligent_golf_mcp import pages, service
from intelligent_golf_mcp.client import PortalError

from . import fixtures


class FakePortal:
    def __init__(self, mapping: dict[str, str]) -> None:
        self.mapping = mapping
        self.calls: list[tuple[str, dict | None]] = []

    def __enter__(self) -> FakePortal:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def get_html(self, path: str, *, params: dict | None = None) -> str:
        self.calls.append((path, params))
        return self.mapping[path]


@pytest.fixture
def portal(monkeypatch):
    fake = FakePortal(
        {
            pages.HANDICAP_RECORD: fixtures.HANDICAP_RECORD,
            pages.ROUND_HISTORY: fixtures.ROUND_HISTORY,
            pages.COMPETITIONS: fixtures.UPCOMING,
            pages.TEE_BOOKING: fixtures.TEE_SHEET,
        }
    )
    monkeypatch.setattr(service, "_portal", lambda: fake)
    return fake


def test_profile_uses_the_handicap_record(portal):
    out = service.profile()
    assert out["name"] == "Alex Golfer"
    assert portal.calls == [(pages.HANDICAP_RECORD, None)]


def test_scores_and_handicap_share_one_page(portal):
    assert service.handicap()["handicap_index"] == 12.3
    assert service.scores(limit=1)["returned"] == 1


def test_results_read_the_round_history(portal):
    out = service.results(limit=1)
    assert out["rounds"][0]["competition"] == "Spring Medal"
    assert portal.calls[0][0] == pages.ROUND_HISTORY


def test_competitions_ask_for_the_future(portal):
    out = service.competitions(limit=2)
    assert out["entered_count"] == 1
    assert portal.calls == [(pages.COMPETITIONS, {"time": "future"})]


def test_tee_times_format_the_date_and_group(portal):
    out = service.tee_times(on="2026-12-05", group=2, available_only=False)
    path, params = portal.calls[0]
    assert path == pages.TEE_BOOKING
    assert params == {"date": "05-12-2026", "course": 1, "group": 2}
    assert out["group"] == "10th"
    assert out["available_only"] is False


def test_tee_times_accept_a_date_and_default_to_the_first_tee(portal):
    out = service.tee_times(on=date(2026, 12, 5))
    assert portal.calls[0][1] == {"date": "05-12-2026", "course": 1, "group": 1}
    assert out["group"] == "1st"


def test_bad_group_and_date_are_rejected():
    with pytest.raises(PortalError, match="group"):
        service.tee_times(group=3)
    with pytest.raises(PortalError, match="date"):
        service.tee_times(on="next tuesday")
