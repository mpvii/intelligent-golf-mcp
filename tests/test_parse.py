from __future__ import annotations

from datetime import date

import pytest

from intelligent_golf_mcp import parse
from intelligent_golf_mcp.client import PortalError

from . import fixtures


def test_profile_reads_the_member_and_club():
    out = parse.profile(fixtures.HANDICAP_RECORD)
    assert out == {
        "name": "Alex Golfer",
        "club": "Example Golf Club",
        "cdh_id": "1234567",
        "handicap_index": 12.3,
        "low_index": 10.1,
        "member_type": "Full",
    }


def test_handicap_summarises_the_record():
    out = parse.handicap(fixtures.HANDICAP_RECORD)
    assert out["handicap_index"] == 12.3
    assert out["low_index"] == 10.1
    assert out["scores_in_record"] == 2
    assert out["last_score_date"] == "2026-11-15"
    assert out["best_differential"] == 15.2


def test_scores_parse_course_tee_and_numbers():
    out = parse.scores(fixtures.HANDICAP_RECORD, limit=1)
    assert out["returned"] == 1
    assert out["scores_in_record"] == 2
    score = out["scores"][0]
    assert score == {
        "play_date": "2026-11-15",
        "course": "Example",
        "tee": "White",
        "course_rating": 70.1,
        "slope": 125,
        "handicap_index_at_time": 12.4,
        "adjusted_gross": 88,
        "pcc": 0,
        "adjusted": None,
        "differential": 15.2,
    }


def test_scores_limit_never_drops_below_one():
    assert parse.scores(fixtures.HANDICAP_RECORD, limit=0)["returned"] == 1


def test_round_history_repairs_unclosed_rows():
    out = parse.rounds(fixtures.ROUND_HISTORY)
    assert out["rounds_in_history"] == 2 and out["returned"] == 2
    first, second = out["rounds"]
    assert first["competition"] == "Spring Medal"
    assert first["competition_id"] == "11"
    assert first["play_date"] == "2026-05-03"
    assert first["tee"] == "White"
    assert first["gross"] == "82"
    assert first["nett"] == 70
    assert first["stableford"] == 34
    assert first["handicap_round"] is True
    assert first["round_id"] == "99"

    assert second["competition"] == "Club Stableford"
    assert second["gross"] == "78 + 2 holes"
    assert second["nett"] is None
    assert second["handicap_round"] is False


def test_upcoming_competitions_carry_entry_status_and_fee():
    out = parse.upcoming_competitions(
        fixtures.UPCOMING, today=date(2026, 12, 2)
    )
    assert out["count"] == 3 and out["entered_count"] == 1
    mixed, stableford, not_open = out["competitions"]
    assert mixed["name"] == "Christmas Mixed"
    assert mixed["date"] == "2026-12-06"
    assert mixed["fee"] == 3.5
    assert mixed["status"] == "Online Signup"
    assert mixed["entered"] is False
    assert mixed["signup_opens"] is None
    assert mixed["signup_closes"] == "2026-12-05"
    assert mixed["competition_id"] == "2349"

    assert stableford["name"] == "Winter Stableford"
    assert stableford["status"] == "Entered"
    assert stableford["entered"] is True
    assert stableford["signup_opens"] is None and stableford["signup_closes"] is None


def test_signup_opens_is_not_mistaken_for_closes():
    out = parse.upcoming_competitions(fixtures.UPCOMING, today=date(2026, 12, 2))
    not_open = out["competitions"][2]
    assert not_open["status"] == "Signup Not Yet Open"
    assert not_open["signup_opens"] == "2026-12-05"
    assert not_open["signup_closes"] is None


def test_upcoming_dates_roll_into_next_year():
    out = parse.upcoming_competitions(
        fixtures.UPCOMING, today=date(2026, 12, 10)
    )
    assert out["competitions"][0]["date"] == "2027-12-06"


def test_tee_times_report_state_without_names():
    out = parse.tee_times(fixtures.TEE_SHEET)
    assert out["date"] == "2026-12-02"
    assert out["count"] == 1 and out["available"] == 1
    assert out["slots"] == [
        {"time": "12:28", "state": "available", "slots_available": 4}
    ]


def test_tee_times_all_states_and_no_other_members_names():
    out = parse.tee_times(fixtures.TEE_SHEET, available_only=False)
    by_time = {s["time"]: s for s in out["slots"]}
    assert by_time["07:00"]["state"] == "closed"
    assert by_time["08:44"]["state"] == "competition"
    assert by_time["12:28"]["state"] == "available"
    assert by_time["12:36"] == {"time": "12:36", "state": "reserved", "players": 1}
    assert by_time["12:44"] == {"time": "12:44", "state": "booked", "players": 2}
    assert "A Player" not in str(out)


def test_missing_tables_are_reported_as_a_changed_site():
    with pytest.raises(PortalError):
        parse.scores("<html><body>no record here</body></html>")
    with pytest.raises(PortalError):
        parse.rounds("<html><body>nothing</body></html>")
    with pytest.raises(PortalError):
        parse.tee_times("<html><body>nothing</body></html>")


def test_profile_hint_only_returns_a_name():
    assert parse.profile_hint(fixtures.HANDICAP_RECORD) == {"name": "Alex Golfer"}
    assert parse.profile_hint("<html></html>") == {}


def test_escaped_apostrophe_in_a_name():
    markup = "<script>var properties = { name: 'Sean O\\'Brien', membertype: 'Full', };</script>"
    assert parse.member_properties(markup)["name"] == "Sean O'Brien"
