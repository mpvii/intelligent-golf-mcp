"""A thin HTTP client for an Intelligent Golf club site.

Every gated page answers ``200`` with the *login* page when there is no live
session, so the status code cannot tell a signed-in response from a signed-out
one. The page title can: it reads ``Login Required`` on the login shell and
``Sorry, we couldn't find this page`` for an unknown path. Those two titles are
the difference between "run login again" and "the site moved".

The client is deliberately dumb about content: it returns HTML, and
:mod:`parse` turns that into the small dictionaries the tools expose.
"""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import urljoin

import httpx

from . import config, pages
from .keychain import StoredSession

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/127.0 Safari/537.36"
)

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


class NotSignedIn(RuntimeError):
    """No usable session: the site served the login page or rejected the cookies."""


class PortalError(RuntimeError):
    """The site answered with an unexpected status or an unknown page."""


def title_of(markup: str) -> str:
    """The page title, tags stripped and entities decoded."""
    match = _TITLE_RE.search(markup or "")
    if not match:
        return ""
    return html.unescape(re.sub(r"<[^>]+>", "", match.group(1))).strip()


class Portal:
    def __init__(
        self,
        session: StoredSession,
        *,
        base_url: str | None = None,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.session = session
        self.base_url = (base_url or config.base_url()).rstrip("/")
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml",
            },
            cookies=session.cookie_jar(),
            follow_redirects=True,
            timeout=timeout,
            transport=transport,
        )

    def __enter__(self) -> Portal:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def url(self, path: str) -> str:
        return urljoin(self.base_url + "/", path.lstrip("/"))

    def _check(self, resp: httpx.Response, what: str) -> None:
        if resp.status_code in (401, 403):
            raise NotSignedIn("session is missing or expired; run login again")
        if resp.status_code == 404:
            raise PortalError(f"{what} returned 404; the site may have changed")
        if resp.status_code >= 500:
            raise PortalError(f"{what} returned HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise PortalError(f"{what} returned HTTP {resp.status_code}: {resp.text[:200]}")

        if "/login.php" in str(resp.url):
            raise NotSignedIn("session is missing or expired; run login again")

        title = title_of(resp.text).lower()
        if "login required" in title:
            raise NotSignedIn("session is missing or expired; run login again")
        if "couldn't find this page" in title or "could not find this page" in title:
            raise PortalError(f"{what} was not found; the site may have changed")

    def get_html(self, path: str, *, params: dict[str, Any] | None = None) -> str:
        resp = self._client.get(path, params=params)
        self._check(resp, path)
        return resp.text

    def check(self) -> bool:
        """Return ``True`` when the stored cookies still reach the member area.

        A ``PortalError`` (rather than a missing session) is allowed to escape:
        it means the site changed shape, which is not the same as signing out.
        """
        try:
            self.get_html(pages.PROFILE)
        except NotSignedIn:
            return False
        return True
