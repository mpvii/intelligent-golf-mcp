"""Tool-friendly read functions: fetch a page, hand it to the parser."""

from __future__ import annotations

from datetime import date, datetime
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
