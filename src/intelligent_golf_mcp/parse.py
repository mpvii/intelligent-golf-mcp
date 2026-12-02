"""Turn Intelligent Golf's HTML into small, stable dictionaries.

The site is server-rendered PHP with no JSON layer for these pages, so the tools
parse the markup. Two things are worth knowing:

* Rows in the round-history table are not closed (``<tr>`` with no ``</tr>``).
  A browser repairs that silently, and so does libxml2 — which is why this module
  uses the ``lxml`` tree builder rather than Python's ``html.parser``.
* Dates are printed for humans ("Sunday 29th November 2026", or without a year
  on the competition lists), so they are normalised to ISO here.

Everything returned is the member's own data, except tee times: those list other
members' slots, so the parser returns *counts*, never names.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from bs4 import BeautifulSoup

from .client import PortalError

_MONTH_DAY = r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]+"
_WEEKDAY = r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"


def _soup(markup: str) -> BeautifulSoup:
    return BeautifulSoup(markup or "", "lxml")


def _clean(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _num(value: Any) -> int | float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "").replace("£", "")
    if not text or text.upper() in {"NR", "-"}:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return int(number) if number.is_integer() else number


def _iso_dmy(value: str | None) -> str | None:
    """``dd/mm/yyyy`` or ``dd-mm-yyyy`` -> ISO."""
    if not value:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _strip_ordinal(text: str) -> str:
    return re.sub(r"(\d)(?:st|nd|rd|th)\b", r"\1", text)


def _iso_long(value: str | None) -> str | None:
    """``Sunday 29th November 2026`` -> ISO."""
    if not value:
        return None
    text = _strip_ordinal(_clean(value))
    for fmt in ("%A %d %B %Y", "%d %B %Y", "%A %d %B", "%d %B"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return parsed.date().isoformat()
    return None


def _iso_short(value: str | None, *, upcoming: bool, today: date | None = None) -> str | None:
    """A date with no year, placed in the sensible year relative to ``today``.

    Upcoming lists show "Saturday 5th December": if that day has passed this
    year, it means next year. Past lists work the other way round.
    """
    if not value:
        return None
    text = _strip_ordinal(_clean(value))
    text = re.sub(rf"^{_WEEKDAY}\s+", "", text)
    try:
        # A fixed leap year keeps 29 February parseable; only month/day are used.
        parsed = datetime.strptime(f"{text} 2000", "%d %B %Y")
    except ValueError:
        return None
    now = today or date.today()
    candidate = date(now.year, parsed.month, parsed.day)
    if upcoming and candidate < now:
        candidate = date(now.year + 1, parsed.month, parsed.day)
    elif not upcoming and candidate > now:
        candidate = date(now.year - 1, parsed.month, parsed.day)
    return candidate.isoformat()


def _split_name_date(
    text: str, *, upcoming: bool, today: date | None = None
) -> tuple[str, str | None]:
    """Split ``"3rd Winter Stableford Saturday 5th December"`` into name + ISO date."""
    cleaned = _clean(text)
    match = re.search(
        rf"(?P<date>{_WEEKDAY}\s+{_MONTH_DAY}(?:\s+\d{{4}})?)",
        cleaned,
    )
    if not match:
        return cleaned, None
    name = _clean(cleaned[: match.start()])
    raw_date = match.group("date")
    if re.search(r"\b\d{4}\b", raw_date):
        return name, _iso_long(raw_date)
    return name, _iso_short(raw_date, upcoming=upcoming, today=today)


# --------------------------------------------------------------------------- #
# shared bits
# --------------------------------------------------------------------------- #


def member_properties(markup: str) -> dict[str, str | None]:
    """The ``var properties`` block the site prints for the signed-in member."""
    match = re.search(r"var\s+properties\s*=\s*\{(?P<body>.*?)\};", markup or "", re.DOTALL)
    body = match.group("body") if match else ""

    def field(key: str) -> str | None:
        hit = re.search(rf"\b{key}\s*:\s*'((?:[^'\\]|\\.)*)'", body)
        return hit.group(1).replace("\\'", "'") if hit else None

    return {"name": field("name"), "member_type": field("membertype")}


def club_name(soup: BeautifulSoup) -> str | None:
    node = soup.select_one(".clubnametext")
    if node:
        return _clean(node.get_text(" ", strip=True))
    for paragraph in soup.find_all("p"):
        text = _clean(paragraph.get_text(" ", strip=True))
        if text.startswith("Home Club:"):
            return _clean(text.split(":", 1)[1])
    return None


def _handicap_facts(soup: BeautifulSoup) -> dict[str, Any]:
    text = _clean(soup.get_text(" ", strip=True))
    cdh = re.search(r"CDH Lifetime ID:\s*(\d+)", text)
    current = re.search(r"Current Handicap Index:\s*([\d.]+)", text)
    low = re.search(r"Low Handicap Index:\s*([\d.]+)", text)
    return {
        "cdh_id": cdh.group(1) if cdh else None,
        "handicap_index": _num(current.group(1)) if current else None,
        "low_index": _num(low.group(1)) if low else None,
    }


# --------------------------------------------------------------------------- #
# profile / handicap
# --------------------------------------------------------------------------- #


def profile_hint(markup: str) -> dict[str, str]:
    name = member_properties(markup).get("name")
    return {"name": name} if name else {}


def profile(markup: str) -> dict[str, Any]:
    soup = _soup(markup)
    props = member_properties(markup)
    facts = _handicap_facts(soup)
    return {
        "name": props.get("name"),
        "club": club_name(soup),
        "cdh_id": facts["cdh_id"],
        "handicap_index": facts["handicap_index"],
        "low_index": facts["low_index"],
        "member_type": props.get("member_type"),
    }


def handicap(markup: str) -> dict[str, Any]:
    soup = _soup(markup)
    rows = _handicap_rows(soup)
    facts = _handicap_facts(soup)
    differentials = [r["differential"] for r in rows if r["differential"] is not None]
    return {
        **facts,
        "scores_in_record": len(rows),
        "last_score_date": rows[0]["play_date"] if rows else None,
        "best_differential": min(differentials) if differentials else None,
    }


def _handicap_rows(soup: BeautifulSoup) -> list[dict[str, Any]]:
    table = soup.find("table", id="hcaprecord")
    if table is None:
        raise PortalError("the handicap record table was not found; the site may have changed")

    rows: list[dict[str, Any]] = []
    for tr in table.find_all("tr")[1:]:
        cells = tr.find_all("td")
        if len(cells) < 7:
            continue
        play_date = _iso_dmy(_clean(cells[0].get_text(" ", strip=True)))
        if not play_date:
            continue
        raw_course = _clean(cells[1].get_text(" ", strip=True))
        match = re.match(
            r"^(?P<course>.+?)\s*\((?P<tee>[^)]+)\)"
            r"(?:\s*CR:\s*(?P<cr>[\d.]+))?"
            r"(?:\s*SR:\s*(?P<sr>\d+))?",
            raw_course,
        )
        rows.append(
            {
                "play_date": play_date,
                "course": _clean(match.group("course")) if match else raw_course,
                "tee": _clean(match.group("tee")) if match else None,
                "course_rating": _num(match.group("cr")) if match else None,
                "slope": _num(match.group("sr")) if match else None,
                "handicap_index_at_time": _num(cells[2].get_text(" ", strip=True)),
                "adjusted_gross": _num(cells[3].get_text(" ", strip=True)),
                "pcc": _num(cells[4].get_text(" ", strip=True)),
                "adjusted": _num(cells[5].get_text(" ", strip=True)),
                "differential": _num(cells[6].get_text(" ", strip=True)),
            }
        )
    return rows


def scores(markup: str, *, limit: int = 20) -> dict[str, Any]:
    soup = _soup(markup)
    rows = _handicap_rows(soup)
    return {
        "scores_in_record": len(rows),
        "returned": min(len(rows), max(1, limit)),
        "scores": rows[: max(1, limit)],
    }


# --------------------------------------------------------------------------- #
# round history
# --------------------------------------------------------------------------- #


def rounds(markup: str, *, limit: int = 20) -> dict[str, Any]:
    soup = _soup(markup)
    table = soup.find("table", id="resultstable")
    if table is None:
        raise PortalError("the round history table was not found; the site may have changed")

    rows: list[dict[str, Any]] = []
    for tr in table.find_all("tr")[1:]:
        cells = tr.find_all("td")
        if len(cells) < 6:
            continue
        play_date = _iso_long(_clean(cells[1].get_text(" ", strip=True)))
        if not play_date:
            continue

        competition_link = cells[0].find("a", href=True)
        competition = _clean(
            (competition_link or cells[0]).get_text(" ", strip=True)
        )
        competition_id = None
        if competition_link:
            hit = re.search(r"compid=(\d+)", competition_link["href"])
            competition_id = hit.group(1) if hit else None

        tee = None
        tee_icon = cells[2].find("i", title=True)
        if tee_icon:
            hit = re.search(r"^(\w+) Tees", tee_icon["title"])
            tee = hit.group(1) if hit else None
        course = _clean(cells[2].get_text(" ", strip=True))

        round_link = cells[3].find("a", href=True)
        round_id = None
        if round_link:
            hit = re.search(r"roundid=(\d+)", round_link["href"])
            round_id = hit.group(1) if hit else None

        marker = cells[0].find("span", title=True)
        rows.append(
            {
                "play_date": play_date,
                "competition": competition,
                "competition_id": competition_id,
                "course": course,
                "tee": tee,
                "gross": _clean(cells[3].get_text(" ", strip=True)) or None,
                "nett": _num(cells[4].get_text(" ", strip=True)),
                "stableford": _num(cells[5].get_text(" ", strip=True)),
                "handicap_round": bool(marker and "handicap" in marker["title"].lower()),
                "round_id": round_id,
            }
        )

    return {
        "rounds_in_history": len(rows),
        "returned": min(len(rows), max(1, limit)),
        "rounds": rows[: max(1, limit)],
    }


# --------------------------------------------------------------------------- #
# competitions
# --------------------------------------------------------------------------- #


def upcoming_competitions(
    markup: str, *, limit: int = 20, today: date | None = None
) -> dict[str, Any]:
    soup = _soup(markup)
    table = next(
        (
            t
            for t in soup.find_all("table")
            if (t.find("tr") is not None and len(t.find("tr").find_all("td")) >= 3)
        ),
        None,
    )
    if table is None:
        raise PortalError("the competition list was not found; the site may have changed")

    competitions: list[dict[str, Any]] = []
    for tr in table.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 3:
            continue

        first = cells[0]
        name_node = first.select_one(".comp-name")
        date_node = first.select_one(".comp-date")
        if name_node is not None:
            name = _clean(name_node.get_text(" ", strip=True))
            raw_date = _clean(date_node.get_text(" ", strip=True)) if date_node else None
        else:
            name, raw_date = _split_name_date(
                first.get_text(" ", strip=True), upcoming=True, today=today
            )
        if not name:
            continue
        when = (
            _iso_long(raw_date)
            if raw_date and re.search(r"\b\d{4}\b", raw_date)
            else _iso_short(raw_date, upcoming=True, today=today)
        )

        fee_text = _clean(cells[1].get_text(" ", strip=True))
        fee = re.search(r"£\s*([\d.]+)", fee_text)
        status = _clean(cells[2].get_text(" ", strip=True))

        competition_id = None
        link = first.find("a", href=re.compile(r"compid=\d+"))
        if link:
            hit = re.search(r"compid=(\d+)", link["href"])
            competition_id = hit.group(1) if hit else None

        # The same element says either "Signup Opens at ... on DATE" or
        # "Signup Closes at ... on DATE"; the label decides which field it is.
        opens = closes = None
        info_node = first.select_one(".comp-signup-time-info")
        if info_node:
            info = _clean(info_node.get_text(" ", strip=True))
            hit = re.search(r"on\s+(\d{2}/\d{2}/\d{4})", info)
            when_signup = _iso_dmy(hit.group(1)) if hit else None
            if when_signup:
                if re.search(r"signup\s+opens", info, re.IGNORECASE):
                    opens = when_signup
                elif re.search(r"signup\s+closes", info, re.IGNORECASE):
                    closes = when_signup

        competitions.append(
            {
                "name": name,
                "date": when,
                "fee": _num(fee.group(1)) if fee else None,
                "status": status or None,
                "entered": status.lower() == "entered",
                "signup_opens": opens,
                "signup_closes": closes,
                "competition_id": competition_id,
            }
        )

    competitions = competitions[: max(1, limit)]
    return {
        "count": len(competitions),
        "entered_count": sum(1 for c in competitions if c["entered"]),
        "competitions": competitions,
    }


# --------------------------------------------------------------------------- #
# tee times
# --------------------------------------------------------------------------- #


def _tee_slot(tr) -> dict[str, Any] | None:
    heading = tr.find("th")
    if heading is None:
        return None
    time = _clean(heading.get_text(" ", strip=True))
    if not re.fullmatch(r"\d{2}:\d{2}", time):
        return None

    content = tr.find("td", class_="row-content")
    actions = tr.find("td", class_="slot-actions")
    text = _clean(content.get_text(" ", strip=True)) if content else ""
    names = [_clean(n.get_text(" ", strip=True)) for n in tr.select("span.player-name")]
    names = [n for n in names if n]
    reserved = [n for n in names if "RESERVED" in n.upper()]
    occupied = [n for n in names if "RESERVED" not in n.upper()]
    can_book = bool(actions and actions.find("a", href=re.compile(r"book=")))

    slot: dict[str, Any] = {"time": time}
    if can_book or "slots available" in text.lower():
        slots = re.search(r"(\d+)\s+slots? available", text, re.IGNORECASE)
        slot["state"] = "available"
        slot["slots_available"] = int(slots.group(1)) if slots else None
    elif "competition in progress" in text.lower():
        slot["state"] = "competition"
        slot["note"] = text
    elif reserved:
        slot["state"] = "reserved"
        slot["players"] = len(occupied)
    elif occupied:
        slot["state"] = "booked"
        slot["players"] = len(occupied)
    else:
        slot["state"] = "closed"
    return slot


def tee_times(markup: str, *, available_only: bool = True) -> dict[str, Any]:
    soup = _soup(markup)
    table = soup.find("table", id="member_teetimes")
    if table is None:
        raise PortalError("the tee sheet was not found; the site may have changed")

    slots = [slot for tr in table.find_all("tr") if (slot := _tee_slot(tr)) is not None]
    shown = [s for s in slots if s["state"] == "available"] if available_only else slots
    date_input = soup.find("input", {"name": "date"})
    return {
        "date": _iso_dmy(date_input.get("value")) if date_input else None,
        "count": len(shown),
        "available": sum(1 for s in slots if s["state"] == "available"),
        "slots": shown,
    }
