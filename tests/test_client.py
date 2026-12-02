from __future__ import annotations

import httpx
import pytest

from intelligent_golf_mcp import pages
from intelligent_golf_mcp.client import NotSignedIn, Portal, PortalError, title_of
from intelligent_golf_mcp.keychain import StoredSession

from . import fixtures


def _session() -> StoredSession:
    return StoredSession(
        cookies=[{"name": "PHPSESSID", "value": "x", "domain": "club.example"}],
        club_host="club.example",
    )


def _portal(handler) -> Portal:
    return Portal(
        _session(), base_url="https://club.example", transport=httpx.MockTransport(handler)
    )


def test_title_of_strips_tags_and_decodes_entities():
    assert title_of("<title>Login Required - A &amp; B</title>") == "Login Required - A & B"
    assert title_of("<html></html>") == ""


def test_login_page_title_means_not_signed_in():
    portal = _portal(lambda req: httpx.Response(200, text=fixtures.LOGIN, request=req))
    with pytest.raises(NotSignedIn):
        portal.get_html(pages.PROFILE)


def test_403_means_not_signed_in():
    portal = _portal(lambda req: httpx.Response(403, text="forbidden", request=req))
    with pytest.raises(NotSignedIn):
        portal.get_html(pages.PROFILE)


def test_404_is_a_site_change():
    portal = _portal(lambda req: httpx.Response(404, text="gone", request=req))
    with pytest.raises(PortalError):
        portal.get_html(pages.PROFILE)


def test_unknown_page_title_is_a_site_change():
    portal = _portal(lambda req: httpx.Response(200, text=fixtures.NOT_FOUND, request=req))
    with pytest.raises(PortalError):
        portal.get_html(pages.PROFILE)


def test_200_passes_through_and_sends_the_cookie():
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["Cookie"] == "PHPSESSID=x"
        assert req.url.path == pages.HANDICAP_RECORD
        return httpx.Response(200, text=fixtures.HANDICAP_RECORD, request=req)

    portal = _portal(handler)
    assert "WHS Handicap Record" in portal.get_html(pages.HANDICAP_RECORD)


def test_check_is_false_for_the_login_shell():
    portal = _portal(lambda req: httpx.Response(200, text=fixtures.LOGIN, request=req))
    assert portal.check() is False


def test_check_is_true_for_a_member_page():
    portal = _portal(lambda req: httpx.Response(200, text=fixtures.HANDICAP_RECORD, request=req))
    assert portal.check() is True


def test_check_does_not_hide_a_changed_site():
    portal = _portal(lambda req: httpx.Response(404, text="gone", request=req))
    with pytest.raises(PortalError):
        portal.check()
