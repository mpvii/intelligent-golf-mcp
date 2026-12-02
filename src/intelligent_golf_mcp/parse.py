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


def _tidy_date_text(value: str) -> str:
    """Normalise ``16 th November`` and ``2nd Dec`` before parsing."""
    text = _clean(value)
    text = re.sub(r"(\d)\s+(st|nd|rd|th)\b", r"\1\2", text, flags=re.IGNORECASE)
    return _strip_ordinal(text)


def _iso_long(value: str | None) -> str | None:
    """``Sunday 29th November 2026`` -> ISO."""
    if not value:
        return None
    text = _tidy_date_text(value)
    for fmt in (
        "%A %d %B %Y",
        "%d %B %Y",
        "%A %d %b %Y",
        "%d %b %Y",
        "%A %d %B",
        "%d %B",
        "%A %d %b",
        "%d %b",
    ):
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
    text = _tidy_date_text(value)
    text = re.sub(rf"^{_WEEKDAY}\s+", "", text)
    parsed = None
    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            # A fixed leap year keeps 29 February parseable; only month/day are used.
            parsed = datetime.strptime(f"{text} 2000", fmt)
            break
        except ValueError:
            continue
    if parsed is None:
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


def _tee_slot(tr, *, include_names: bool = False) -> dict[str, Any] | None:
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
    if include_names:
        slot["names"] = names
    return slot


def _tee_table(markup: str):
    soup = _soup(markup)
    table = soup.find("table", id="member_teetimes")
    if table is None:
        raise PortalError("the tee sheet was not found; the site may have changed")
    return soup, table


def tee_times(markup: str, *, available_only: bool = True) -> dict[str, Any]:
    soup, table = _tee_table(markup)
    slots = [slot for tr in table.find_all("tr") if (slot := _tee_slot(tr)) is not None]
    shown = [s for s in slots if s["state"] == "available"] if available_only else slots
    date_input = soup.find("input", {"name": "date"})
    return {
        "date": _iso_dmy(date_input.get("value")) if date_input else None,
        "count": len(shown),
        "available": sum(1 for s in slots if s["state"] == "available"),
        "slots": shown,
    }


def _name_tokens(value: str) -> list[str]:
    return [t for t in re.sub(r"[^a-z ]", " ", value.casefold()).split() if t]


def _same_member(candidate: str, name: str) -> bool:
    """``Smith, Alex`` and ``Alex Smith`` both match the member's name."""
    wanted = _name_tokens(name)
    seen = _name_tokens(candidate)
    return bool(wanted) and all(token in seen for token in wanted)


def find_bookings(
    markup: str, name: str, *, day: str | None = None, tee: str | None = None
) -> list[dict[str, Any]]:
    """Slots on one tee sheet that the member is in.

    Only the member's own group is named: ``partners`` are the other players in
    the same slot, never anybody else on the sheet.
    """
    soup, table = _tee_table(markup)
    if day is None:
        date_input = soup.find("input", {"name": "date"})
        day = _iso_dmy(date_input.get("value")) if date_input else None

    found: list[dict[str, Any]] = []
    for tr in table.find_all("tr"):
        slot = _tee_slot(tr, include_names=True)
        if slot is None:
            continue
        names = slot.get("names") or []
        occupied = [n for n in names if "RESERVED" not in n.upper()]
        if not any(_same_member(n, name) for n in occupied):
            continue
        found.append(
            {
                "date": day,
                "tee": tee,
                "time": slot["time"],
                "players": len(occupied),
                "partners": [n for n in occupied if not _same_member(n, name)],
            }
        )
    return found


# --------------------------------------------------------------------------- #
# round scorecard
# --------------------------------------------------------------------------- #

_SCORECARD_LABELS = ("Hole", "Yards", "SI", "Par", "Score", "Stableford")


def _scorecard_table(soup: BeautifulSoup):
    for table in soup.find_all("table"):
        for tr in table.find_all("tr"):
            cells = tr.find_all(["th", "td"])
            if cells and _clean(cells[0].get_text(" ", strip=True)) == "Hole":
                return table
    return None


def _scorecard_rows(table) -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for tr in table.find_all("tr"):
        cells = [_clean(c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"])]
        if cells and cells[0] in _SCORECARD_LABELS:
            rows[cells[0]] = cells[1:]
    return rows


def _cell(rows: dict[str, list[str]], label: str, index: int) -> str | None:
    values = rows.get(label) or []
    return values[index] if index < len(values) else None


def round_detail(markup: str, *, round_id: str | None = None) -> dict[str, Any]:
    """The hole-by-hole scorecard behind one ``round_id``."""
    soup = _soup(markup)
    table = _scorecard_table(soup)
    if table is None:
        raise PortalError("the scorecard table was not found; the site may have changed")
    rows = _scorecard_rows(table)
    if "Hole" not in rows:
        raise PortalError("the scorecard has no hole row; the site may have changed")

    holes: list[dict[str, Any]] = []
    for hole in range(1, 19):
        # The sheet has OUT between the nines: holes 1-9, OUT, 10-18, IN, TOTAL.
        index = hole - 1 if hole <= 9 else hole
        raw = _cell(rows, "Score", index)
        if raw is None or raw == "-":
            score, no_return = None, False
        elif raw.upper() == "NR":
            score, no_return = None, True
        else:
            score, no_return = _num(raw), False
        holes.append(
            {
                "hole": hole,
                "par": _num(_cell(rows, "Par", index)),
                "si": _num(_cell(rows, "SI", index)),
                "yards": _num(_cell(rows, "Yards", index)),
                "score": score,
                "stableford": _num(_cell(rows, "Stableford", index)),
                "no_return": no_return,
            }
        )

    def split_at(index: int) -> dict[str, Any]:
        return {
            "gross": _num(_cell(rows, "Score", index)),
            "points": _num(_cell(rows, "Stableford", index)),
        }

    title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    competition_hit = re.search(r"scored by .*?\((?P<comp>.*)\)\s*$", title)
    competition = _clean(competition_hit.group("comp")) if competition_hit else None

    first_cell = ""
    first_row = table.find("tr")
    if first_row is not None:
        first_cell_node = first_row.find(["th", "td"])
        if first_cell_node is not None:
            first_cell = _clean(first_cell_node.get_text(" ", strip=True))

    name = member_properties(markup).get("name")
    if not name:
        name_hit = re.match(r"(?P<name>[A-Z][\w' .-]+?)\s*\(\d+\)", first_cell)
        name = _clean(name_hit.group("name")) if name_hit else None

    handicap = allowance = None
    handicap_hit = re.search(r"\((\d+)\)\s*\(([^)]+)\)", first_cell)
    if handicap_hit:
        handicap = _num(handicap_hit.group(1))
        allowance = _clean(handicap_hit.group(2))

    raw_date = re.search(rf"{_WEEKDAY}\s+{_MONTH_DAY}(?:\s+\d{{4}})?", first_cell)
    if raw_date:
        date_text = raw_date.group(0)
        when = (
            _iso_long(date_text)
            if re.search(r"\d{4}", date_text)
            else _iso_short(date_text, upcoming=False)
        )
    else:
        when = None

    course = tee = None
    if first_row is not None:
        cells = first_row.find_all(["th", "td"])
        if len(cells) > 1:
            location = _clean(cells[1].get_text(" ", strip=True))
            course, _, tee = location.partition(" - ")
            tee = re.sub(r"\s*Tees?$", "", tee) or None

    result = None
    for line in soup.get_text("\n").splitlines():
        if "Result:" in line:
            result = _clean(line.split("Result:", 1)[1])
            break

    played = [h for h in holes if h["score"] is not None or h["no_return"]]
    return {
        "round_id": round_id,
        "player": name,
        "competition": competition,
        "date": when,
        "course": course or None,
        "tee": tee or None,
        "playing_handicap": handicap,
        "allowance": allowance,
        "result": result,
        "holes_played": len(played),
        "blobs": sum(1 for h in played if h["stableford"] == 0),
        "net_birdies_or_better": sum(
            1 for h in played if (h["stableford"] or 0) >= 3
        ),
        "front": split_at(9),
        "back": split_at(19),
        "total": split_at(20),
        "holes": holes,
    }


# --------------------------------------------------------------------------- #
# competition detail, entrants' view and leaderboard
# --------------------------------------------------------------------------- #


def _signup_dates(text: str) -> tuple[str | None, str | None]:
    hit = re.search(r"on\s+(\d{2}/\d{2}/\d{4})", text or "")
    when = _iso_dmy(hit.group(1)) if hit else None
    if not when:
        return None, None
    if re.search(r"signup\s+opens", text, re.IGNORECASE):
        return when, None
    if re.search(r"signup\s+closes", text, re.IGNORECASE):
        return None, when
    return None, None


def _people(value: str | None) -> list[str]:
    return [
        _clean(part)
        for part in re.split(r"\s*(?:,|&|\band\b)\s*", value or "")
        if _clean(part)
    ]


def _entry_field(text: str, label: str) -> str | None:
    stops = (
        r"(?:Additional team:|Team members:|Partners:|Playing at|"
        r"Fees:|Withdraw|View|Competition is|$)"
    )
    hit = re.search(rf"{label}\s*(?P<value>.*?)(?=\s*{stops})", text, re.IGNORECASE)
    return _clean(hit.group("value")) if hit else None


def _clock(value: str) -> str:
    hour, _, minute = value.strip().partition(":")
    return f"{int(hour):02d}:{minute}"


def competition_detail(
    markup: str, *, today: date | None = None
) -> dict[str, Any]:
    """Entry status, tee time and playing partners for one competition."""
    soup = _soup(markup)
    title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    name = re.sub(r"\s*-\s*Competition Details\s*$", "", title, flags=re.IGNORECASE)
    if not name:
        heading = next(
            (
                _clean(h.get_text(" ", strip=True))
                for h in soup.find_all(["h2", "h3"])
                if _clean(h.get_text(" ", strip=True)) not in ("", "Course Status")
            ),
            None,
        )
        name = heading

    details_node = soup.select_one(".comp-details")
    details = _clean(details_node.get_text(" ", strip=True)) if details_node else ""
    raw_date = re.search(rf"{_WEEKDAY}\s+{_MONTH_DAY}(?:\s+\d{{4}})?", details)
    if raw_date:
        date_text = raw_date.group(0)
        when = (
            _iso_long(date_text)
            if re.search(r"\d{4}", date_text)
            else _iso_short(date_text, upcoming=True, today=today)
        )
    else:
        when = None

    # The site prints "<name> <date> <course> , Tees - ..."; anchor on the date
    # so a course whose name starts with a capital is not glued to the date.
    course = None
    if raw_date:
        tail = details[raw_date.end() :]
        course_hit = re.match(r"\s*(?P<course>.+?)\s*,?\s*Tees\b", tail)
        if course_hit:
            course = _clean(course_hit.group("course"))

    tees = None
    tees_hit = re.search(
        r"Tees\s*-\s*([A-Z][a-z]+(?:\s*\([^)]*\))?"
        r"(?:,\s*[A-Z][a-z]+(?:\s*\([^)]*\))?)*)",
        details,
    )
    if tees_hit:
        tees = _clean(tees_hit.group(1))

    box = soup.select_one(".comp-signup-box") or soup.select_one(
        ".comp-signup-info-box"
    )
    entry_text = _clean(box.get_text(" ", strip=True)) if box else ""

    entered = "you are entered" in entry_text.casefold()
    tee_time = None
    tee_hit = re.search(r"Playing at (\d{1,2}:\d{2})", entry_text)
    if tee_hit:
        tee_time = _clock(tee_hit.group(1))

    partners = _people(_entry_field(entry_text, "Partners:"))
    team = _people(_entry_field(entry_text, "Team members:"))
    additional_team = _people(_entry_field(entry_text, "Additional team:"))

    opens, closes = _signup_dates(entry_text)
    if not entry_text:
        opens, closes = _signup_dates(details)

    fee = None
    fee_node = soup.select_one(".comp-fees-list")
    fee_text = _clean(fee_node.get_text(" ", strip=True)) if fee_node else ""
    fee_hit = re.search(r"£\s*([\d.]+)", fee_text)
    if fee_hit:
        fee = _num(fee_hit.group(1))

    entries = None
    entries_hit = re.search(r"Current Entries:\s*(\d+)", _clean(soup.get_text(" ", strip=True)))
    if entries_hit:
        entries = int(entries_hit.group(1))

    lower = entry_text.casefold()
    if entered:
        status = "Entered"
    elif "signup not yet open" in lower:
        status = "Signup Not Yet Open"
    elif "online signup" in lower or "signup closes" in lower:
        status = "Online Signup"
    elif "closed" in lower:
        status = "Signup Closed"
    else:
        status = None

    return {
        "competition": name,
        "date": when,
        "course": course,
        "tees": tees,
        "status": status,
        "entered": entered,
        "tee_time": tee_time,
        "partners": partners,
        "team": team,
        "additional_team": additional_team,
        "fee": fee,
        "entries": entries,
        "signup_opens": opens,
        "signup_closes": closes,
        "entry_note": entry_text or None,
    }


def competition_results(
    markup: str, *, limit: int = 200, today: date | None = None
) -> dict[str, Any]:
    """The published leaderboard for one competition, with the member's row."""
    soup = _soup(markup)
    title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else None
    member = member_properties(markup).get("name")

    when = None
    for heading in soup.find_all(["h1", "h2", "h3", "h4"]):
        text = _clean(heading.get_text(" ", strip=True))
        hit = re.search(rf"{_WEEKDAY}\s+{_MONTH_DAY}(?:\s+\d{{4}})?", text)
        if hit:
            date_text = hit.group(0)
            when = (
                _iso_long(date_text)
                if re.search(r"\d{4}", date_text)
                else _iso_short(date_text, upcoming=False, today=today)
            )
            break

    table = None
    columns: list[str] = []
    for candidate in soup.find_all("table"):
        rows = candidate.find_all("tr")
        if not rows:
            continue
        header = [_clean(c.get_text(" ", strip=True)) for c in rows[0].find_all(["th", "td"])]
        if len(header) >= 2 and header[0].casefold() in {"team", "results", "player", "name"}:
            table, columns = candidate, header
            break
    if table is None:
        return {
            "competition": title,
            "date": when,
            "metric": None,
            "count": 0,
            "results": [],
            "mine": None,
        }

    all_results: list[dict[str, Any]] = []
    for tr in table.find_all("tr")[1:]:
        cells = [_clean(c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"])]
        if len(cells) < 3 or not cells[0]:
            continue
        score_text = cells[-1]
        score = _num(score_text)
        entry = cells[1]
        all_results.append(
            {
                "position": cells[0],
                "entry": entry,
                "score": score if score is not None else score_text,
                "is_me": bool(member and member.casefold() in entry.casefold()),
                "extra": cells[2:-1] or None,
            }
        )

    mine = next((row for row in all_results if row["is_me"]), None)
    shown = all_results[: max(1, limit)]
    return {
        "competition": title,
        "date": when,
        "metric": columns[-1] if columns else None,
        "field_size": len(all_results),
        "count": len(shown),
        "results": shown,
        "mine": mine,
    }


# --------------------------------------------------------------------------- #
# club pages: course status, news, diary
# --------------------------------------------------------------------------- #


def course_status(markup: str) -> dict[str, Any]:
    soup = _soup(markup)
    box = soup.select_one(".courseStatus")
    if box is None:
        raise PortalError("the course status box was not found; the site may have changed")

    block = box.select_one(".status p") or box
    updated = None
    updated_node = block.select_one(".updated")
    if updated_node is not None:
        updated_text = _clean(updated_node.get_text(" ", strip=True))
        updated = _iso_long(re.sub(r"^Updated:\s*", "", updated_text, flags=re.IGNORECASE))
        updated_node.extract()

    text = _clean(block.get_text(" ", strip=True))
    bullets = [_clean(part) for part in re.split(r"(?:^|\s)-\s+", text) if _clean(part)]
    status = bullets[0].rstrip(".") if bullets else None
    return {
        "status": status,
        "notes": bullets[1:],
        "updated": updated,
    }


def news(markup: str, *, limit: int = 10) -> dict[str, Any]:
    soup = _soup(markup)
    items: list[dict[str, Any]] = []
    for body in soup.select(".media-body"):
        heading = body.select_one(".media-heading")
        if heading is None:
            continue
        date_node = body.select_one(".news-date")
        summary_node = body.select_one(".news-summary")
        link = body.select_one("a.read-more") or body.select_one("a[href*=newsitem]")
        summary = _clean(summary_node.get_text(" ", strip=True)) if summary_node else ""
        summary = re.sub(r"\s*Read More\.{0,3}\s*$", "", summary)
        href = link.get("href") if link else None
        news_id = None
        if href:
            hit = re.search(r"newsitem=(\d+)", href)
            news_id = hit.group(1) if hit else None
        items.append(
            {
                "title": _clean(heading.get_text(" ", strip=True)),
                "date": _iso_long(date_node.get_text(" ", strip=True)) if date_node else None,
                "summary": summary or None,
                "news_id": news_id,
                "url": f"/{href.lstrip('/')}" if href else None,
            }
        )
    shown = items[: max(1, limit)]
    return {"count": len(shown), "news": shown}


def diary(markup: str, *, month: int, year: int, limit: int = 40) -> dict[str, Any]:
    soup = _soup(markup)
    table = soup.find("table", id="diaryTable")
    if table is None:
        raise PortalError("the diary table was not found; the site may have changed")

    events: list[dict[str, Any]] = []
    current_day: int | None = None
    for tr in table.find_all("tr"):
        cells = tr.find_all(["th", "td"])
        if not cells:
            continue
        first = _clean(cells[0].get_text(" ", strip=True))
        day_hit = re.fullmatch(rf"{_WEEKDAY}\s+(\d{{1,2}})(?:st|nd|rd|th)?", first)
        if day_hit:
            current_day = int(day_hit.group(1))

        link = tr.find("a", href=re.compile(r"(?:events\.php\?event=|compid=)\d+"))
        if link is None or current_day is None:
            continue
        title = _clean(link.get_text(" ", strip=True))
        if not title:
            continue
        try:
            when = date(year, month, current_day)
        except ValueError:
            continue

        row_text = _clean(tr.get_text(" ", strip=True))
        times = re.search(r"\b(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})\b", row_text)
        href = link["href"]
        event_hit = re.search(r"event=(\d+)", href)
        comp_hit = re.search(r"compid=(\d+)", href)
        events.append(
            {
                "date": when.isoformat(),
                "start": _clock(times.group(1)) if times else None,
                "end": _clock(times.group(2)) if times else None,
                "title": title,
                "event_id": event_hit.group(1) if event_hit else None,
                "competition_id": comp_hit.group(1) if comp_hit else None,
            }
        )

    events.sort(key=lambda e: (e["date"], e["start"] or ""))
    shown = events[: max(1, limit)]
    return {"month": month, "year": year, "count": len(shown), "events": shown}
