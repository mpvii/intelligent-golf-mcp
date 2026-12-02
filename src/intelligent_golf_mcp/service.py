"""Tool-friendly read functions: fetch a page, hand it to the parser."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from . import pages, parse
from .client import Portal, PortalError
from .session import current_session


def _portal() -> Portal:
    """One connection per tool call; tests swap this for a mock transport."""
    return Portal(current_session())


def profile() -> dict[str, Any]:
    with _portal() as portal:
        return parse.profile(portal.get_html(pages.HANDICAP_RECORD))


def handicap() -> dict[str, Any]:
    with _portal() as portal:
        return parse.handicap(portal.get_html(pages.HANDICAP_RECORD))


def scores(*, limit: int = 20) -> dict[str, Any]:
    with _portal() as portal:
        return parse.scores(portal.get_html(pages.HANDICAP_RECORD), limit=limit)


def results(*, limit: int = 20) -> dict[str, Any]:
    with _portal() as portal:
        return parse.rounds(portal.get_html(pages.ROUND_HISTORY), limit=limit)


def competitions(*, limit: int = 20) -> dict[str, Any]:
    with _portal() as portal:
        markup = portal.get_html(pages.COMPETITIONS, params={"time": "future"})
    return parse.upcoming_competitions(markup, limit=limit)


def _tee_day(value: str | date | None) -> str:
    """Accept ISO or ``dd-mm-yyyy`` (or a date); return the form's format."""
    if value is None:
        return date.today().strftime("%d-%m-%Y")
    if isinstance(value, date):
        return value.strftime("%d-%m-%Y")
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%d-%m-%Y")
        except ValueError:
            continue
    raise PortalError("date must be YYYY-MM-DD or DD-MM-YYYY")


def tee_times(
    *, on: str | date | None = None, group: int = 1, available_only: bool = True
) -> dict[str, Any]:
    if group not in (1, 2):
        raise PortalError("group must be 1 (1st tee) or 2 (10th tee)")
    params = {"date": _tee_day(on), "course": 1, "group": group}
    with _portal() as portal:
        markup = portal.get_html(pages.TEE_BOOKING, params=params)
    data = parse.tee_times(markup, available_only=available_only)
    data["group"] = "1st" if group == 1 else "10th"
    data["available_only"] = available_only
    return data


def _numeric_id(value: str | int, label: str) -> str:
    text = str(value).strip()
    if not text.isdigit():
        raise PortalError(f"{label} must be a numeric id")
    return text


def round_scorecard(round_id: str | int) -> dict[str, Any]:
    """One round, hole by hole."""
    rid = _numeric_id(round_id, "round_id")
    with _portal() as portal:
        markup = portal.get_html(pages.ROUND_DETAIL, params={"roundid": rid})
    return parse.round_detail(markup, round_id=rid)


def competition(competition_id: str | int) -> dict[str, Any]:
    """Entry status, tee time and partners for one competition."""
    cid = _numeric_id(competition_id, "competition_id")
    with _portal() as portal:
        markup = portal.get_html(
            pages.COMPETITION_DETAIL, params={"tab": "details", "compid": cid}
        )
    data = parse.competition_detail(markup)
    data["competition_id"] = cid
    return data


def leaderboard(competition_id: str | int, *, limit: int = 200) -> dict[str, Any]:
    """The published results table for one competition."""
    cid = _numeric_id(competition_id, "competition_id")
    with _portal() as portal:
        markup = portal.get_html(pages.COMPETITION_RESULTS, params={"compid": cid})
    data = parse.competition_results(markup, limit=limit)
    data["competition_id"] = cid
    return data


def course_status() -> dict[str, Any]:
    with _portal() as portal:
        return parse.course_status(portal.get_html(pages.COURSE_STATUS))


def news(*, limit: int = 10) -> dict[str, Any]:
    with _portal() as portal:
        return parse.news(portal.get_html(pages.NEWS), limit=limit)


def diary(
    *, month: int | None = None, year: int | None = None, limit: int = 40
) -> dict[str, Any]:
    today = date.today()
    chosen_month = int(month) if month is not None else today.month
    chosen_year = int(year) if year is not None else today.year
    if not 1 <= chosen_month <= 12:
        raise PortalError("month must be between 1 and 12")
    if not 2000 <= chosen_year <= 2100:
        raise PortalError("year looks wrong")
    params = {"month": chosen_month, "year": chosen_year, "view": "calendarmonth"}
    with _portal() as portal:
        markup = portal.get_html(pages.DIARY, params=params)
    return parse.diary(markup, month=chosen_month, year=chosen_year, limit=limit)


def bookings(*, days: int = 14) -> dict[str, Any]:
    """Tee slots the member is in, scanning both tees from today.

    This is one request per day per tee: the site has no "my bookings" page.
    """
    days = int(days)
    if not 1 <= days <= 60:
        raise PortalError("days must be between 1 and 60")

    start = date.today()
    name: str | None = None
    found: list[dict[str, Any]] = []
    with _portal() as portal:
        for offset in range(days):
            day = start + timedelta(days=offset)
            for group in (1, 2):
                markup = portal.get_html(
                    pages.TEE_BOOKING,
                    params={
                        "date": day.strftime("%d-%m-%Y"),
                        "course": 1,
                        "group": group,
                    },
                )
                if name is None:
                    name = parse.member_properties(markup).get("name")
                if not name:
                    continue
                found.extend(
                    parse.find_bookings(
                        markup,
                        name,
                        day=day.isoformat(),
                        tee="1st" if group == 1 else "10th",
                    )
                )
    return {
        "name": name,
        "from": start.isoformat(),
        "to": (start + timedelta(days=days - 1)).isoformat(),
        "days": days,
        "count": len(found),
        "bookings": found,
    }
