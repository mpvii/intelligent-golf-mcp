"""Which Intelligent Golf club site this machine talks to.

Intelligent Golf gives every club its own subdomain under
``intelligentgolf.co.uk`` (``myclub.intelligentgolf.co.uk``), and some clubs
also serve the same application on a custom domain. The club is therefore
configuration, not a constant in the code: the repository stays generic and one
person's club never ends up in it.

Set ``IG_CLUB`` to a subdomain or a full host:

    IG_CLUB=myclub
    IG_CLUB=myclub.intelligentgolf.co.uk
    IG_CLUB=https://golf.example.com
"""

from __future__ import annotations

import os
from urllib.parse import urlparse

ENV_VAR = "IG_CLUB"

DEFAULT_SUFFIX = "intelligentgolf.co.uk"


class ConfigError(RuntimeError):
    """The club site has not been configured."""


def _raw(club: str | None = None) -> str:
    value = club or os.environ.get(ENV_VAR) or ""
    value = value.strip()
    if not value:
        raise ConfigError(
            f"no club configured: set {ENV_VAR} (for example {ENV_VAR}=myclub) "
            "or pass --club"
        )
    return value


def base_url(club: str | None = None) -> str:
    """Return the club's origin, without a trailing slash."""
    value = _raw(club)
    if value.startswith(("http://", "https://")):
        return value.rstrip("/")
    host = value if "." in value else f"{value}.{DEFAULT_SUFFIX}"
    return f"https://{host}"


def host(club: str | None = None) -> str:
    """Return the club's hostname, used as the credential-store account name."""
    return urlparse(base_url(club)).netloc


def site_name(club: str | None = None) -> str:
    """A short label for messages: the club subdomain, without the IG suffix."""
    hostname = host(club)
    suffix = f".{DEFAULT_SUFFIX}"
    return hostname[: -len(suffix)] if hostname.endswith(suffix) else hostname
