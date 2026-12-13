"""MCP server and CLI.

Tools are read-only except ``ig_login``/``ig_logout``, which touch only this
machine's Keychain or Credential Manager entry — never the golf club account
itself. Signing in never sends a member id or PIN from this process: the browser
window takes them.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from mcp.server import MCPServer

from . import config, pages, remote, service, session
from .client import NotSignedIn, Portal, PortalError, title_of
from .config import ConfigError
from .remote import RemoteError
from .session import LoginError, LoginUnavailable

# The same instructions whoever serves the tools: stdio, bearer HTTP or OAuth.
INSTRUCTIONS = (
    "Read-only access to the signed-in user's Intelligent Golf club account. "
    "Call ig_status first. If it reports signed_in=false, tell the user to "
    "run `intelligent-golf-mcp login` (or call ig_login) before asking for "
    "data. ig_profile and ig_handicap give the WHS handicap, ig_scores the "
    "handicap record, ig_results the member's own round history, "
    "ig_competitions the upcoming competitions and whether they have entered, "
    "and ig_tee_times the bookable tee slots for a date. For one competition "
    "use ig_competition (tee time and partners) and ig_leaderboard; "
    "ig_round gives the hole-by-hole scorecard behind a round_id, "
    "ig_bookings finds the member's own tee reservations, and "
    "ig_course_status / ig_news / ig_diary cover the club's noticeboard. "
    "Nothing writes to the club site."
)

mcp = MCPServer("ig", instructions=INSTRUCTIONS)


def _guarded(fn, *args, **kwargs) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except ConfigError as exc:
        return {"error": str(exc), "hint": "set IG_CLUB to your club's subdomain"}
    except (NotSignedIn, LoginError, PortalError) as exc:
        return {"error": str(exc), "hint": "run `intelligent-golf-mcp login` and try again"}


# --------------------------------------------------------------------------- #
# MCP tools
# --------------------------------------------------------------------------- #


@mcp.tool()
def ig_status() -> dict[str, Any]:
    """Whether the machine holds a live session for the configured club."""
    try:
        return session.status()
    except Exception as exc:  # noqa: BLE001 - status must never crash a client
        return {"signed_in": False, "error": str(exc)}


@mcp.tool()
def ig_login(force: bool = False, timeout_seconds: int = 300) -> dict[str, Any]:
    """Open a browser for the member to sign in; store only the session cookies.

    The member types their own member id and PIN in the window. Requires the
    optional ``login`` extra and a desktop session.
    """
    try:
        return session.login(timeout=float(timeout_seconds), force=force)
    except (LoginUnavailable, LoginError) as exc:
        return {"error": str(exc)}


@mcp.tool()
def ig_logout() -> dict[str, Any]:
    """Remove the stored session from the Keychain or Credential Manager."""
    try:
        return {"removed": session.logout()}
    except Exception as exc:  # noqa: BLE001 - configuration is not signed in
        return {"error": str(exc)}


@mcp.tool()
def ig_profile() -> dict[str, Any]:
    """Name, club, CDH id, current/low Handicap Index and member type."""
    return _guarded(service.profile)


@mcp.tool()
def ig_handicap() -> dict[str, Any]:
    """Current Handicap Index, Low Index and a summary of the WHS record."""
    return _guarded(service.handicap)


@mcp.tool()
def ig_scores(limit: int = 20) -> dict[str, Any]:
    """The WHS handicap record: date, course, tee, gross, PCC and differential.

    The record holds at most 20 scores; ``limit`` only trims the list.
    """
    return _guarded(service.scores, limit=limit)


@mcp.tool()
def ig_results(limit: int = 20) -> dict[str, Any]:
    """Every round in the member's history: competition, date, course, gross,
    nett and Stableford points, newest first."""
    return _guarded(service.results, limit=limit)


@mcp.tool()
def ig_competitions(limit: int = 20) -> dict[str, Any]:
    """Upcoming competitions: fee, entry status, and when signup opens/closes."""
    return _guarded(service.competitions, limit=limit)


@mcp.tool()
def ig_competition(competition_id: str) -> dict[str, Any]:
    """One competition: entry status, fee, tee time, partners and team members.

    ``competition_id`` comes from ``ig_competitions`` or ``ig_results``.
    """
    return _guarded(service.competition, competition_id)


@mcp.tool()
def ig_leaderboard(competition_id: str, limit: int = 200) -> dict[str, Any]:
    """Published results for one competition, with the member's own row.

    The field is named, because a leaderboard is public club results.
    """
    return _guarded(service.leaderboard, competition_id, limit=limit)


@mcp.tool()
def ig_round(round_id: str) -> dict[str, Any]:
    """Hole-by-hole scorecard for one round: par, SI, score, points and splits."""
    return _guarded(service.round_scorecard, round_id)


@mcp.tool()
def ig_bookings(days: int = 14) -> dict[str, Any]:
    """The member's own tee reservations over the next ``days`` (max 60).

    Scans both the 1st and 10th tees, because the site has no "my bookings"
    page. Only the names in the member's own slot are returned as ``partners``.
    """
    return _guarded(service.bookings, days=days)


@mcp.tool()
def ig_course_status() -> dict[str, Any]:
    """The club's course status and winter rules, with the time it was updated."""
    return _guarded(service.course_status)


@mcp.tool()
def ig_news(limit: int = 10) -> dict[str, Any]:
    """Club news items: title, date, summary and link to the full item."""
    return _guarded(service.news, limit=limit)


@mcp.tool()
def ig_diary(month: int | None = None, year: int | None = None, limit: int = 40) -> dict[str, Any]:
    """The club diary for a month: events, times and competition links."""
    return _guarded(service.diary, month=month, year=year, limit=limit)


@mcp.tool()
def ig_tee_times(
    date: str | None = None, group: int = 1, available_only: bool = True
) -> dict[str, Any]:
    """Bookable tee slots for a date (default today).

    ``date`` is ``YYYY-MM-DD``; ``group`` is 1 for the 1st tee or 2 for the 10th.
    Only counts are returned for taken slots — never other members' names.
    """
    return _guarded(service.tee_times, on=date, group=group, available_only=available_only)


# Every tool, in definition order, so a second server instance (the HTTP one,
# which needs its own auth settings) can offer exactly the same set.
TOOLS = [
    ig_status,
    ig_login,
    ig_logout,
    ig_profile,
    ig_handicap,
    ig_scores,
    ig_results,
    ig_competitions,
    ig_competition,
    ig_leaderboard,
    ig_round,
    ig_bookings,
    ig_course_status,
    ig_news,
    ig_diary,
    ig_tee_times,
]


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def _print(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _discover(out_dir: str) -> None:
    """Save the raw pages so parsers can be tuned against real markup."""
    from pathlib import Path

    from bs4 import BeautifulSoup

    target = Path(out_dir).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    found: set[str] = set()
    with Portal(session.current_session()) as portal:
        everything = {**pages.MEMBER_PAGES, **pages.PUBLIC_PAGES}
        for name, path in everything.items():
            try:
                markup = portal.get_html(path)
            except Exception as exc:  # noqa: BLE001 - keep going, report per page
                print(f"{name}: {exc}", file=sys.stderr)
                continue
            (target / f"{name}.html").write_text(markup, encoding="utf-8")
            print(
                f"{name}: {len(markup)} chars · {title_of(markup)!r} "
                f"-> {target / f'{name}.html'}",
                file=sys.stderr,
            )
            soup = BeautifulSoup(markup, "html.parser")
            for anchor in soup.find_all("a", href=True):
                href = anchor["href"].strip()
                if href.startswith("/") and not href.startswith("//") and "?" not in href:
                    found.add(href)

    if found:
        print("\ninternal links without a query string:", file=sys.stderr)
        for href in sorted(found):
            print(f"  {href}", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="intelligent-golf-mcp")
    parser.add_argument(
        "--club",
        help="club subdomain or host (overrides IG_CLUB), e.g. myclub",
    )
    sub = parser.add_subparsers(dest="command")

    p_login = sub.add_parser("login", help="sign in through a browser window")
    p_login.add_argument("--timeout", type=int, default=int(session.DEFAULT_TIMEOUT))
    p_login.add_argument("--force", action="store_true", help="sign in even if a session works")
    p_login.add_argument("--headless", action="store_true")

    sub.add_parser("status", help="show whether a live session is stored")
    sub.add_parser("logout", help="remove the stored session")

    p_discover = sub.add_parser("discover", help="save pages as HTML for parser tuning")
    p_discover.add_argument("--out", default="samples")

    sub.add_parser("serve", help="run the MCP server on stdio (default)")

    p_http = sub.add_parser(
        "http",
        help="serve Streamable HTTP for a hosted client such as the ChatGPT app",
    )
    p_http.add_argument(
        "--host",
        default="127.0.0.1",
        help="bind address (loopback by default; put a tunnel in front, do not bind publicly)",
    )
    p_http.add_argument("--port", type=int, default=8000)
    p_http.add_argument("--path", default="/mcp")

    args = parser.parse_args(argv)

    if args.club:
        import os

        os.environ[config.ENV_VAR] = args.club

    if args.command in (None, "serve"):
        mcp.run(transport="stdio")
        return

    if args.command == "http":
        try:
            remote.serve(host=args.host, port=args.port, path=args.path)
        except RemoteError as exc:
            print(str(exc), file=sys.stderr)
            raise SystemExit(1) from exc
        return

    if args.command == "login":
        try:
            _print(
                session.login(
                    timeout=float(args.timeout), force=args.force, headless=args.headless
                )
            )
        except (LoginUnavailable, LoginError, ConfigError) as exc:
            print(str(exc), file=sys.stderr)
            raise SystemExit(1) from exc
        return

    if args.command == "status":
        try:
            _print(session.status())
        except ConfigError as exc:
            print(str(exc), file=sys.stderr)
            raise SystemExit(1) from exc
        return

    if args.command == "logout":
        try:
            _print({"removed": session.logout()})
        except ConfigError as exc:
            print(str(exc), file=sys.stderr)
            raise SystemExit(1) from exc
        return

    if args.command == "discover":
        try:
            _discover(args.out)
        except (NotSignedIn, LoginError, ConfigError) as exc:
            print(str(exc), file=sys.stderr)
            raise SystemExit(1) from exc
        return


if __name__ == "__main__":
    main()
