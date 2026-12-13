"""The HTTP face of the server, for a hosted assistant.

``serve`` (stdio) is local-only: the client has to spawn the process, so a
hosted assistant such as the ChatGPT app cannot use it. This module serves the
same tools over Streamable HTTP on a port, for a tunnel or reverse proxy to
publish over HTTPS, so ChatGPT's connector can reach them.

Two authentication modes, because the clients differ:

* **OAuth** (``IG_PUBLIC_URL`` set) — what ChatGPT's connectors accept. The
  server is its own authorization server (see :mod:`oauth`): the connector
  registers, the assistant opens a consent page, and the password on that page is
  ``IG_HTTP_TOKEN``. Tokens then travel as ``Authorization: Bearer``.
* **A bearer token** (no public URL) — what Codex, Claude and ``curl`` use. A
  static secret in the header, no browser involved.

Both are mandatory off loopback: without a secret the server refuses the bind
rather than publishing a member's account to anyone who finds the URL.

Two more things make that safe to expose:

* **Stateless requests.** Every POST carries its own JSON-RPC message and no
  conversation state is kept, so a client that reconnects (or a proxy that
  round-robins) cannot wedge a session.
* **No new authority.** The HTTP face exposes exactly the tools ``serve`` does,
  all read-only, and the only state it touches is the session cookies already in
  this machine's credential store.
"""

from __future__ import annotations

import hmac
import os
from typing import Any

TOKEN_ENV = "IG_HTTP_TOKEN"
PUBLIC_URL_ENV = "IG_PUBLIC_URL"
LOOPBACK = {"127.0.0.1", "localhost", "::1", "::"}


class RemoteError(RuntimeError):
    """The HTTP face cannot be served as asked."""


class BearerGate:
    """Reject anything that does not carry the shared bearer token.

    A plain ASGI middleware, so it wraps the whole MCP app: the token is checked
    before a single JSON-RPC message is parsed.
    """

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self._expected = token.encode()

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":  # pragma: no cover - lifespan
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        presented = headers.get(b"authorization", b"").decode("latin-1")
        scheme, _, value = presented.partition(" ")
        if scheme.lower() == "bearer" and hmac.compare_digest(
            value.strip().encode(), self._expected
        ):
            await self.app(scope, receive, send)
            return

        body = b'{"error":"unauthorized"}'
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"www-authenticate", b'Bearer realm="intelligent-golf-mcp"'),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def token_from_env() -> str:
    return (os.environ.get(TOKEN_ENV) or "").strip()


def build_app(
    *,
    host: str = "127.0.0.1",
    path: str = "/mcp",
    token: str = "",
    public_url: str = "",
    state_path: Any | None = None,
    server: Any | None = None,
):
    """The Streamable HTTP app: OAuth when a public URL is given, else a bearer gate."""
    from mcp.server.transport_security import TransportSecuritySettings

    from . import oauth

    if server is None:
        from .server import mcp as server

    # Behind a tunnel the Host header is the tunnel's name, not this machine's,
    # so DNS-rebinding protection would reject every request. The token (or the
    # OAuth consent) is the boundary instead. Without a secret the bind is
    # loopback-only and the SDK's own protection stays on.
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False)
        if (token or public_url)
        else None
    )

    if public_url:
        provider = oauth.SingleUserOAuth(
            public_url=public_url, password=token, state_path=state_path
        )
        authorized = _authorized_server(provider, public_url)
        return authorized.streamable_http_app(
            streamable_http_path=path,
            stateless_http=True,
            host=host,
            transport_security=security,
        )

    app = server.streamable_http_app(
        streamable_http_path=path,
        stateless_http=True,
        host=host,
        transport_security=security,
    )
    if token:
        app.add_middleware(BearerGate, token=token)
    return app


def _authorized_server(provider: Any, public_url: str) -> Any:
    """A second server instance that carries the OAuth settings.

    ``MCPServer`` fixes its auth at construction, and the stdio server has none:
    serving the same tools under OAuth means a server built for it, with the same
    tool functions attached.
    """
    from mcp.server import MCPServer
    from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions

    from . import oauth
    from . import server as tools

    configured = MCPServer(
        tools.mcp.name,
        title=tools.mcp.title,
        instructions=tools.INSTRUCTIONS,
        auth=AuthSettings(
            issuer_url=public_url,
            resource_server_url=public_url,
            # Single user, one audience: the token verifier is this server's own
            # store, so there is no audience to check against.
            validate_token_resource=False,
            client_registration_options=ClientRegistrationOptions(enabled=True),
        ),
        auth_server_provider=provider,
    )
    for tool in tools.TOOLS:
        configured.add_tool(tool)
    configured.custom_route(oauth.CONSENT_PATH, ["GET", "POST"])(consent_handler(provider))
    return configured


def consent_handler(provider: Any):
    """``GET``/``POST /consent``: the one page that turns a password into a token."""

    async def consent(request: Any):
        from starlette.responses import HTMLResponse, RedirectResponse

        from . import oauth

        if request.method == "GET":
            waiting = provider.pending(request.query_params.get("request", ""))
            if waiting is None:
                return HTMLResponse(_expired(), status_code=404)
            return HTMLResponse(oauth.consent_page(waiting))

        form = await request.form()
        waiting = provider.pending(str(form.get("request", "")))
        if waiting is None:
            return HTMLResponse(_expired(), status_code=404)
        try:
            return RedirectResponse(
                provider.approve(waiting.request, str(form.get("password", ""))),
                status_code=302,
            )
        except oauth.ConsentError as exc:
            return HTMLResponse(oauth.consent_page(waiting, error=str(exc)), status_code=401)

    return consent


def _expired() -> str:
    from . import oauth

    return oauth.authorize_url_error(
        "This consent link has expired. Ask the assistant to reconnect."
    )


def serve(
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
    path: str = "/mcp",
    token: str | None = None,
    public_url: str | None = None,
) -> None:
    """Run the HTTP face until interrupted. Raises ``RemoteError`` on misuse."""
    token = token_from_env() if token is None else token.strip()
    public_url = (public_url if public_url is not None else os.environ.get(PUBLIC_URL_ENV, ""))
    public_url = public_url.strip().rstrip("/")

    if not token and host not in LOOPBACK:
        raise RemoteError(
            f"refusing to listen on {host} without a secret: set {TOKEN_ENV} to a long "
            "random string, or bind 127.0.0.1 and put a tunnel in front of it"
        )
    if token and len(token) < 16:
        raise RemoteError(f"{TOKEN_ENV} is too short to be a secret; use 32+ random characters")
    if public_url and not token:
        raise RemoteError(
            f"OAuth needs a consent password: set {TOKEN_ENV} (the password you will type "
            "on the consent page)"
        )
    if public_url and not public_url.startswith("https://"):
        print(
            f"warning: {PUBLIC_URL_ENV} is not https; ChatGPT will refuse a plain-http URL",
            flush=True,
        )

    try:
        import uvicorn
    except ImportError as exc:  # pragma: no cover - uvicorn ships with mcp
        raise RemoteError("serving HTTP needs uvicorn: pip install uvicorn") from exc

    app = build_app(host=host, path=path, token=token, public_url=public_url)
    mode = (
        f"OAuth, consent at {public_url}/consent"
        if public_url
        else ("bearer token required" if token else "no auth, loopback only")
    )
    print(
        f"intelligent-golf-mcp listening on http://{host}:{port}{path} ({mode}); "
        "publish it with a tunnel, not by binding a public interface",
        flush=True,
    )
    uvicorn.run(app, host=host, port=port, log_level="info")
