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


def test_round_detail_reads_the_scorecard():
    out = parse.round_detail(fixtures.ROUND_DETAIL, round_id="99")
    assert out["round_id"] == "99"
    assert out["player"] == "Alex Golfer"
    assert out["competition"] == "Winter Stableford"
    assert out["date"] == "2026-11-29"
    assert out["course"] == "Example Golf Course"
    assert out["tee"] == "White"
    assert out["playing_handicap"] == 12
    assert out["allowance"] == "95% allowance"
    assert out["result"] == "33 Points"
    assert out["holes_played"] == 18
    assert out["blobs"] == 1
    assert out["net_birdies_or_better"] == 2
    assert out["front"] == {"gross": None, "points": 15}
    assert out["back"] == {"gross": 35, "points": 18}
    assert out["total"] == {"gross": None, "points": 33}
    ninth = out["holes"][8]
    assert ninth["hole"] == 9 and ninth["no_return"] is True and ninth["score"] is None
    assert ninth["stableford"] == 0 and ninth["par"] == 4 and ninth["si"] == 11


def test_round_detail_rejects_a_page_without_a_card():
    with pytest.raises(PortalError):
        parse.round_detail("<html><body>no card</body></html>")


def test_competition_detail_reads_team_partners_and_tee_time():
    out = parse.competition_detail(
        fixtures.COMPETITION_DETAIL, today=date(2026, 12, 2)
    )
    assert out["competition"] == "Winter League Matchday 5"
    assert out["date"] == "2026-12-13"
    assert out["course"] == "Example Golf Course"
    assert out["tees"] == "White (Men), Red (Ladies)"
    assert out["status"] == "Entered" and out["entered"] is True
    assert out["tee_time"] == "09:32"
    assert out["team"] == ["Alex Golfer", "Jo Partner"]
    assert out["additional_team"] == ["Sam Partner", "Chris Rival"]
    assert out["partners"] == []
    assert out["fee"] == 4.0
    assert out["entries"] == 24


def test_competition_detail_reports_an_open_signup():
    out = parse.competition_detail(
        fixtures.COMPETITION_DETAIL_OPEN, today=date(2026, 12, 2)
    )
    assert out["competition"] == "Christmas Mixed"
    assert out["date"] == "2026-12-06"
    assert out["status"] == "Online Signup"
    assert out["entered"] is False
    assert out["signup_closes"] == "2026-12-05"
    assert out["signup_opens"] is None


def test_competition_results_find_the_member():
    out = parse.competition_results(
        fixtures.COMPETITION_RESULTS, today=date(2026, 12, 2)
    )
    assert out["competition"] == "Winter Stableford"
    assert out["date"] == "2026-11-29"
    assert out["metric"] == "Points"
    assert out["field_size"] == 3 and out["count"] == 3
    assert out["mine"]["position"] == "2nd"
    assert out["mine"]["score"] == 35
    assert [row["is_me"] for row in out["results"]] == [False, True, False]


def test_course_status_splits_the_bullets_and_date():
    out = parse.course_status(fixtures.COURSE_STATUS)
    assert out["status"] == "COURSE OPEN"
    assert out["updated"] == "2026-12-02"
    assert out["notes"] == [
        "CASUAL GOLF RULES Preferred Lies 6ins in the fairways.",
        "Winter Wheels required on Electric Trolleys.",
    ]


def test_news_items_carry_a_date_and_clean_summary():
    out = parse.news(fixtures.NEWS)
    assert out["count"] == 2
    first = out["news"][0]
    assert first == {
        "title": "Christmas Party",
        "date": "2026-11-16",
        "summary": "Join us for a festive evening.",
        "news_id": "46",
        "url": "/news.php?newsitem=46",
    }


def test_diary_lists_events_with_times_and_links():
    out = parse.diary(fixtures.DIARY, month=12, year=2026)
    assert out["count"] == 4
    assert [e["title"] for e in out["events"]] == [
        "Club Night",
        "Pro Shop",
        "Lunch",
        "Winter Stableford",
    ]
    club_night, pro_shop, _, stableford = out["events"]
    assert club_night["date"] == "2026-12-01" and club_night["start"] is None
    assert pro_shop["start"] == "09:00" and pro_shop["event_id"] == "301"
    assert stableford["date"] == "2026-12-05"
    assert (stableford["start"], stableford["end"]) == ("08:04", "12:44")
    assert stableford["competition_id"] == "2755"


def test_find_bookings_names_only_your_own_group():
    found = parse.find_bookings(fixtures.TEE_SHEET, "Alex Golfer", tee="1st")
    assert found == [
        {
            "date": "2026-12-02",
            "tee": "1st",
            "time": "13:00",
            "players": 2,
            "partners": ["Sam Partner"],
        }
    ]
    assert parse.find_bookings(fixtures.TEE_SHEET, "Nobody Else") == []


def test_find_bookings_accepts_surname_first():
    markup = fixtures.TEE_SHEET.replace("Alex Golfer", "Golfer, Alex")
    assert parse.find_bookings(markup, "Alex Golfer")[0]["time"] == "13:00"


def test_club_pages_report_a_changed_site():
    with pytest.raises(PortalError):
        parse.course_status("<html></html>")
    with pytest.raises(PortalError):
        parse.diary("<html></html>", month=12, year=2026)
