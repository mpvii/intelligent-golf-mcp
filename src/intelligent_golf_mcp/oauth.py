"""A one-user OAuth 2.1 authorization server for the HTTP face.

ChatGPT's connectors accept OAuth or "no authentication" — the web app has no
field for a static API key. A public endpoint with no auth would hand a member's
account to anyone who finds the URL, so the HTTP face acts as its own
authorization server instead: dynamic client registration, PKCE, a single
consent screen guarded by the server's own password, and access tokens bound to
this machine.

The threat model is a household, not a tenant farm: one user, one password, one
grant, no roles and no scopes worth naming. That is why the state is a small
JSON file the server owns rather than a database, and why the password is the
same ``IG_HTTP_TOKEN`` the bearer mode uses — one secret to rotate, one place to
look.

The file is written 0600 where there are POSIX permissions. On Windows there are
none to set (``chmod`` only toggles the read-only bit), so it relies on the
ACL of the user profile it lives in — the same place the browser keeps its own
cookies. Either way it holds access tokens, not the club's session: deleting it
revokes this server's clients and nothing about the club account.

The MCP SDK does the protocol heavy lifting (RFC 8414/9728 metadata, 7591
registration, PKCE S256 verification, token-endpoint client authentication);
this module only decides who may have a token.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from string import Template
from urllib.parse import urlencode

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    RefreshToken,
    TokenError,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

CONSENT_PATH = "/consent"
ACCESS_TTL = 12 * 3600
REFRESH_TTL = 90 * 86400
CODE_TTL = 300.0
PASSWORD_ENV = "IG_HTTP_TOKEN"
PUBLIC_URL_ENV = "IG_PUBLIC_URL"
STATE_ENV = "IG_OAUTH_STATE"

DEFAULT_STATE = Path.home() / ".cache" / "intelligent-golf-mcp" / "oauth.json"


class ConsentError(RuntimeError):
    """The consent screen could not grant access."""


@dataclass
class PendingConsent:
    """One ``/authorize`` request waiting for the password."""

    request: str
    client_id: str
    client_name: str
    redirect_uri: str
    state: str | None
    scopes: list[str]
    code_challenge: str
    redirect_uri_provided_explicitly: bool
    resource: str | None


def _now() -> float:
    return time.time()


class SingleUserOAuth:
    """The authorization server: clients, codes and tokens, in one JSON file."""

    def __init__(self, *, public_url: str, password: str, state_path: Path | None = None) -> None:
        self.public_url = public_url.rstrip("/")
        self._password = password
        self._path = Path(state_path) if state_path is not None else _default_state_path()
        self._clients: dict[str, OAuthClientInformationFull] = {}
        self._codes: dict[str, AuthorizationCode] = {}
        self._access: dict[str, AccessToken] = {}
        self._refresh: dict[str, RefreshToken] = {}
        self._pending: dict[str, PendingConsent] = {}
        self._load()

    # ----------------------------------------------------------------- state

    def _load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        try:
            self._clients = {
                key: OAuthClientInformationFull.model_validate(value)
                for key, value in (raw.get("clients") or {}).items()
            }
            self._codes = {
                key: AuthorizationCode.model_validate(value)
                for key, value in (raw.get("codes") or {}).items()
            }
            self._access = {
                key: AccessToken.model_validate(value)
                for key, value in (raw.get("access") or {}).items()
            }
            self._refresh = {
                key: RefreshToken.model_validate(value)
                for key, value in (raw.get("refresh") or {}).items()
            }
            self._pending = {
                key: PendingConsent(**value) for key, value in (raw.get("pending") or {}).items()
            }
        except (TypeError, ValueError):
            # A file we cannot read is a file we do not trust: start clean rather
            # than hand out tokens we cannot describe.
            self._clients, self._codes, self._access = {}, {}, {}
            self._refresh, self._pending = {}, {}
        self._prune()

    def _prune(self) -> None:
        now = _now()
        self._codes = {k: v for k, v in self._codes.items() if v.expires_at > now}
        self._access = {
            k: v for k, v in self._access.items() if v.expires_at is None or v.expires_at > now
        }
        self._refresh = {
            k: v for k, v in self._refresh.items() if v.expires_at is None or v.expires_at > now
        }

    def _save(self) -> None:
        self._prune()
        payload = {
            "clients": {k: v.model_dump(mode="json") for k, v in self._clients.items()},
            "codes": {k: v.model_dump(mode="json") for k, v in self._codes.items()},
            "access": {k: v.model_dump(mode="json") for k, v in self._access.items()},
            "refresh": {k: v.model_dump(mode="json") for k, v in self._refresh.items()},
            "pending": {k: asdict(v) for k, v in self._pending.items()},
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload), encoding="utf-8")
        os.chmod(temporary, 0o600)
        temporary.replace(self._path)

    # --------------------------------------------------------------- clients

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return self._clients.get(client_id)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        self._clients[client_info.client_id] = client_info
        self._save()

    # -------------------------------------------------------------- authorize

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        """Park the request and send the browser to the consent screen."""
        request = secrets.token_urlsafe(16)
        self._pending[request] = PendingConsent(
            request=request,
            client_id=client.client_id,
            client_name=client.client_name or client.client_id,
            redirect_uri=str(params.redirect_uri),
            state=params.state,
            scopes=params.scopes or [],
            code_challenge=params.code_challenge,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=params.resource,
        )
        self._save()
        return f"{self.public_url}{CONSENT_PATH}?{urlencode({'request': request})}"

    def pending(self, request: str) -> PendingConsent | None:
        """The waiting request behind a consent screen, if it is still waiting."""
        return self._pending.get(request)

    def approve(self, request: str, password: str) -> str:
        """Check the password, mint a code, and return the redirect back to the client."""
        waiting = self._pending.get(request)
        if waiting is None:
            raise ConsentError("this request has expired; start again from the assistant")
        if not hmac.compare_digest(password.encode(), self._password.encode()):
            raise ConsentError("wrong password")
        del self._pending[request]

        code = secrets.token_urlsafe(32)
        self._codes[code] = AuthorizationCode(
            code=code,
            scopes=waiting.scopes,
            expires_at=_now() + CODE_TTL,
            client_id=waiting.client_id,
            code_challenge=waiting.code_challenge,
            redirect_uri=waiting.redirect_uri,
            redirect_uri_provided_explicitly=waiting.redirect_uri_provided_explicitly,
            resource=waiting.resource,
        )
        self._save()

        query = {"code": code}
        if waiting.state is not None:
            query["state"] = waiting.state
        separator = "&" if "?" in waiting.redirect_uri else "?"
        return f"{waiting.redirect_uri}{separator}{urlencode(query)}"

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        code = self._codes.get(authorization_code)
        if code is None or code.client_id != client.client_id or code.expires_at <= _now():
            return None
        return code

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        if self._codes.pop(authorization_code.code, None) is None:
            raise TokenError(error="invalid_grant", error_description="the code is not known")
        token = self._issue(
            client.client_id, authorization_code.scopes, authorization_code.resource
        )
        self._save()
        return token

    # ----------------------------------------------------------------- tokens

    def _issue(self, client_id: str, scopes: list[str], resource: str | None) -> OAuthToken:
        access = secrets.token_urlsafe(32)
        refresh = secrets.token_urlsafe(48)
        self._access[access] = AccessToken(
            token=access,
            client_id=client_id,
            scopes=scopes,
            expires_at=int(_now()) + ACCESS_TTL,
            resource=resource,
        )
        self._refresh[refresh] = RefreshToken(
            token=refresh,
            client_id=client_id,
            scopes=scopes,
            expires_at=int(_now()) + REFRESH_TTL,
            resource=resource,
        )
        return OAuthToken(
            access_token=access,
            expires_in=ACCESS_TTL,
            scope=" ".join(scopes),
            refresh_token=refresh,
        )

    async def load_access_token(self, token: str) -> AccessToken | None:
        found = self._access.get(token)
        if found is None or (found.expires_at is not None and found.expires_at <= _now()):
            return None
        return found

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        found = self._refresh.get(refresh_token)
        if found is None or found.client_id != client.client_id:
            return None
        if found.expires_at is not None and found.expires_at <= _now():
            return None
        return found

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        if self._refresh.pop(refresh_token.token, None) is None:
            raise TokenError(
                error="invalid_grant", error_description="the refresh token is not known"
            )
        token = self._issue(
            client.client_id, scopes or refresh_token.scopes, refresh_token.resource
        )
        self._save()
        return token

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        self._access.pop(token.token, None)
        self._refresh.pop(token.token, None)
        self._save()


def _default_state_path() -> Path:
    configured = (os.environ.get(STATE_ENV) or "").strip()
    return Path(configured).expanduser() if configured else DEFAULT_STATE


CONSENT_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Allow access to intelligent-golf-mcp</title>
<style>
  :root { color-scheme: light dark; }
  body { margin: 0; font: 16px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
         display: grid; place-items: center; min-height: 100vh;
         background: #f6f6f4; color: #1b1b1a; }
  main { width: min(28rem, calc(100vw - 3rem)); background: #fff; border: 1px solid #e3e3df;
         border-radius: 14px; padding: 1.75rem; box-shadow: 0 10px 30px rgba(0,0,0,.06); }
  h1 { font-size: 1.15rem; margin: 0 0 .5rem; }
  p { margin: 0 0 1.25rem; color: #4a4a46; }
  label { display: block; font-size: .85rem; font-weight: 600; margin-bottom: .4rem; }
  input { width: 100%; box-sizing: border-box; padding: .6rem .7rem; font: inherit;
          border: 1px solid #cfcfc9; border-radius: 9px; }
  button { margin-top: 1.1rem; width: 100%; padding: .65rem; font: inherit; font-weight: 600;
           color: #fff; background: #1b6b3a; border: 0; border-radius: 9px; cursor: pointer; }
  .error { color: #a3291f; font-weight: 600; }
  .note { margin: 1rem 0 0; font-size: .8rem; color: #6b6b66; }
  @media (prefers-color-scheme: dark) {
    body { background: #141414; color: #f2f2ef; }
    main { background: #1d1d1c; border-color: #2e2e2c; }
    p, .note { color: #b3b3ac; }
    input { background: #141414; color: inherit; border-color: #3a3a37; }
  }
</style>
</head>
<body>
<main>
  <h1>Allow access to your club account</h1>
  <p><strong>$client_name</strong> is asking to read your Intelligent Golf account: handicap,
     rounds, competitions, your bookings and the club pages. It cannot change or book anything.</p>
  <form method="post" action="$action">
    <input type="hidden" name="request" value="$request">
    <label for="password">Server password</label>
    <input id="password" name="password" type="password" autocomplete="current-password"
           required autofocus>
    <button type="submit">Allow</button>
  </form>
  $error
  <p class="note">This is the IG_HTTP_TOKEN the server was started with. Nothing is read until
     you allow it, and revoking it means removing the app from the assistant.</p>
</main>
</body>
</html>
"""


def consent_page(page: PendingConsent, *, action: str = CONSENT_PATH, error: str = "") -> str:
    # A Template, not str.format: the stylesheet is full of braces.
    return Template(CONSENT_HTML).substitute(
        client_name=_escape(page.client_name),
        request=_escape(page.request),
        action=_escape(action),
        error=f'<p class="error">{_escape(error)}</p>' if error else "",
    )


def _escape(value: str) -> str:
    from html import escape

    return escape(value, quote=True)


def authorize_url_error(message: str) -> str:
    """A plain page for a consent link that is stale or forged."""
    return (
        "<!doctype html><meta charset='utf-8'>"
        "<title>intelligent-golf-mcp</title>"
        "<body style='font:16px/1.5 -apple-system,sans-serif;margin:3rem'>"
        f"<h1 style='font-size:1.1rem'>Cannot connect</h1><p>{_escape(message)}</p>"
    )
