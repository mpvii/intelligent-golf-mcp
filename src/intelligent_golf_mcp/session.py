"""Signing in: drive a real browser, capture the session, leave the PIN alone.

Intelligent Golf has no OAuth. Its only sign-in is a form asking for a member id
and a PIN, so the honest way to authenticate on someone's behalf is *not* to hold
the PIN — it is to open a browser, let the member type it, and keep only the
resulting cookies.

This module is the only place that needs Playwright, and Playwright is an
optional dependency: reading tools work with just the stored cookies.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from urllib.parse import urlparse

from . import config, keychain, pages
from .client import Portal, PortalError
from .keychain import StoredSession

DEFAULT_TIMEOUT = 300.0


class LoginError(RuntimeError):
    """Sign-in could not be started or did not complete."""


class LoginUnavailable(LoginError):
    """Playwright is not installed."""


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _club_cookies(cookies: list[dict], host: str) -> list[dict]:
    """Keep cookies that belong to the club host or one of its parents.

    Intelligent Golf sets cookies on the club subdomain; it may also set one on
    ``intelligentgolf.co.uk``. Anything else in the browser (analytics, other
    sites) is dropped rather than written to the Keychain.
    """
    kept: list[dict] = []
    for cookie in cookies:
        domain = (cookie.get("domain") or "").lstrip(".").lower()
        if domain and (host == domain or host.endswith("." + domain)):
            kept.append(cookie)
    return kept


def _profile_hint(session: StoredSession) -> dict:
    """Read the member's name, best-effort, to label the stored session."""
    try:
        from . import parse

        with Portal(session) as portal:
            return parse.profile_hint(portal.get_html(pages.PROFILE))
    except Exception:  # noqa: BLE001 - a hint is optional, never fail the login
        return {}


def current_session() -> StoredSession:
    host = config.host()
    blob = keychain.load_blob(host)
    if not blob:
        raise LoginError("not signed in; run `intelligent-golf-mcp login`")
    session = StoredSession.from_blob(blob)
    if session.club_host and session.club_host != host:
        raise LoginError(
            f"the stored session belongs to {session.club_host}; sign in to {host} again"
        )
    return session


def status() -> dict:
    host = config.host()
    club = config.site_name()
    blob = keychain.load_blob(host)
    if not blob:
        return {
            "signed_in": False,
            "club": club,
            "club_host": host,
            "reason": "no session stored",
        }

    session = StoredSession.from_blob(blob)
    hint = session.profile_hint if isinstance(session.profile_hint, dict) else {}
    result = {
        "signed_in": False,
        "club": club,
        "club_host": host,
        "saved_at": session.saved_at,
        "cookie_count": len(session.cookies),
    }
    if hint.get("name"):
        result["name"] = hint["name"]

    with Portal(session) as portal:
        try:
            result["signed_in"] = portal.check()
        except PortalError as exc:
            result["error"] = str(exc)

    if result["signed_in"] and not result.get("name"):
        live = _profile_hint(session)
        if live.get("name"):
            result["name"] = live["name"]
    return result


def logout() -> bool:
    return keychain.delete_blob(config.host())


def login(*, timeout: float = DEFAULT_TIMEOUT, force: bool = False, headless: bool = False) -> dict:
    """Open the club site, wait for the member to sign in, store the cookies.

    Returns a summary. Raises ``LoginError`` on timeout and ``LoginUnavailable``
    when Playwright is missing.
    """
    host = config.host()
    base = config.base_url()

    if not force:
        blob = keychain.load_blob(host)
        if blob:
            session = StoredSession.from_blob(blob)
            with Portal(session) as portal:
                if portal.check():
                    return {"already_signed_in": True, **status()}

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise LoginUnavailable(
            "login needs Playwright: pip install 'intelligent-golf-mcp[login]' "
            "&& playwright install chromium"
        ) from exc

    hint: dict = {}
    saved: dict | None = None

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        context = browser.new_context()
        page = context.new_page()
        try:
            page.goto(base + pages.LOGIN, wait_until="domcontentloaded")
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline and not page.is_closed():
                # The login page carries the same title as a gated page while
                # signed out, so only verify after the browser has left it.
                on_login = urlparse(page.url).path.endswith("/login.php")
                cookies = _club_cookies(context.cookies(), host)
                if cookies and not on_login:
                    session = StoredSession(cookies=cookies, club_host=host)
                    with Portal(session) as portal:
                        if portal.check():
                            hint = _profile_hint(session)
                            saved = {
                                "cookies": cookies,
                                "club_host": host,
                                "saved_at": _utcnow(),
                                "profile_hint": hint,
                            }
                            break
                page.wait_for_timeout(1000)
        finally:
            context.close()
            browser.close()

    if saved is None:
        raise LoginError(
            f"no signed-in session after {int(timeout)}s; "
            "make sure the browser reached the member area"
        )

    keychain.save_blob(host, saved)
    return {
        "signed_in": True,
        "club": config.site_name(),
        "saved_at": saved["saved_at"],
        "cookie_count": len(saved["cookies"]),
        **{k: v for k, v in hint.items() if v},
    }
