"""The OAuth mode: the flow ChatGPT's connector actually performs.

Register (DCR), authorize, the consent page, PKCE code exchange, then a real MCP
request with the issued token, and a refresh. This is the whole contract with
the chat app, so it runs end to end through the ASGI app rather than against the
provider alone.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import platform
import secrets
import time
from urllib.parse import parse_qs, urlparse

import pytest
from starlette.testclient import TestClient

from intelligent_golf_mcp import oauth, remote

PUBLIC_URL = "https://ig.example.test"
PASSWORD = "consent-password-0123456789abcdef"
REDIRECT = "https://chatgpt.example/connector/callback"
MCP_HEADERS = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


@pytest.fixture
def app(tmp_path):
    return remote.build_app(
        token=PASSWORD, public_url=PUBLIC_URL, state_path=tmp_path / "oauth.json"
    )


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def _register(client: TestClient) -> dict:
    response = client.post(
        "/register",
        json={
            "redirect_uris": [REDIRECT],
            "token_endpoint_auth_method": "none",
            "client_name": "ChatGPT",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _authorize(client: TestClient, client_id: str, challenge: str, state: str = "abc123"):
    return client.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": REDIRECT,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
        },
        follow_redirects=False,
    )


def _consent_request(url: str) -> str:
    return parse_qs(urlparse(url).query)["request"][0]


def _grant(client: TestClient) -> dict:
    """Everything up to and including the access token."""
    registered = _register(client)
    verifier, challenge = _pkce()
    authorize = _authorize(client, registered["client_id"], challenge)
    assert authorize.status_code == 302

    page = client.get(authorize.headers["location"].replace(PUBLIC_URL, ""))
    assert page.status_code == 200 and "Server password" in page.text

    approved = client.post(
        "/consent",
        data={"request": _consent_request(authorize.headers["location"]), "password": PASSWORD},
        follow_redirects=False,
    )
    assert approved.status_code == 302
    query = parse_qs(urlparse(approved.headers["location"]).query)
    assert query["state"][0] == "abc123"

    exchanged = client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "code": query["code"][0],
            "client_id": registered["client_id"],
            "code_verifier": verifier,
            "redirect_uri": REDIRECT,
        },
    )
    assert exchanged.status_code == 200, exchanged.text
    return {"client": registered, "token": exchanged.json()}


def test_registration_issues_a_client_id(client):
    registered = _register(client)
    assert registered["client_id"]
    assert "client_secret" not in registered  # a public client with PKCE


def test_authorize_sends_the_browser_to_the_consent_page(client):
    registered = _register(client)
    _, challenge = _pkce()
    response = _authorize(client, registered["client_id"], challenge)
    assert response.status_code == 302
    assert response.headers["location"].startswith(f"{PUBLIC_URL}/consent?request=")


def test_the_consent_page_names_the_client_and_asks_for_the_password(client):
    registered = _register(client)
    _, challenge = _pkce()
    response = _authorize(client, registered["client_id"], challenge)
    page = client.get(response.headers["location"].replace(PUBLIC_URL, ""))
    assert "ChatGPT" in page.text
    assert 'type="password"' in page.text


def test_a_wrong_password_is_refused_and_the_request_survives(client):
    registered = _register(client)
    _, challenge = _pkce()
    response = _authorize(client, registered["client_id"], challenge)
    request = _consent_request(response.headers["location"])

    refused = client.post(
        "/consent", data={"request": request, "password": "not-it"}, follow_redirects=False
    )
    assert refused.status_code == 401
    assert "wrong password" in refused.text

    # The right password still works afterwards: a typo does not cost a reconnect.
    accepted = client.post(
        "/consent", data={"request": request, "password": PASSWORD}, follow_redirects=False
    )
    assert accepted.status_code == 302


def test_the_full_flow_issues_a_token_that_reaches_the_tools(client):
    granted = _grant(client)
    token = granted["token"]["access_token"]

    listed = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={**MCP_HEADERS, "authorization": f"Bearer {token}"},
    )
    assert listed.status_code == 200, listed.text
    assert "ig_status" in listed.text


def test_the_mcp_route_still_refuses_an_unsigned_request(client):
    refused = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers=MCP_HEADERS,
    )
    assert refused.status_code == 401


def test_a_refresh_token_buys_a_new_access_token(client):
    granted = _grant(client)
    refreshed = client.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": granted["token"]["refresh_token"],
            "client_id": granted["client"]["client_id"],
        },
    )
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["access_token"] != granted["token"]["access_token"]


def test_a_stale_consent_link_is_a_404(client):
    assert client.get("/consent", params={"request": "made-up"}).status_code == 404


def test_state_survives_a_restart(tmp_path):
    """A tunnel restart must not force a re-connect in ChatGPT."""
    first = remote.build_app(
        token=PASSWORD, public_url=PUBLIC_URL, state_path=tmp_path / "oauth.json"
    )
    with TestClient(first) as one:
        granted = _grant(one)

    second = remote.build_app(
        token=PASSWORD, public_url=PUBLIC_URL, state_path=tmp_path / "oauth.json"
    )
    with TestClient(second) as two:
        listed = two.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={
                **MCP_HEADERS,
                "authorization": f"Bearer {granted['token']['access_token']}",
            },
        )
    assert listed.status_code == 200, listed.text


def test_the_state_file_is_private_where_permissions_exist(tmp_path):
    with TestClient(
        remote.build_app(
            token=PASSWORD, public_url=PUBLIC_URL, state_path=tmp_path / "oauth.json"
        )
    ) as client:
        _grant(client)

    state = tmp_path / "oauth.json"
    assert state.exists()
    if platform.system() != "Windows":
        # Windows has no mode to set: there the file leans on the profile's ACL.
        assert state.stat().st_mode & 0o777 == 0o600


def test_the_well_known_documents_describe_this_server(client):
    """ChatGPT reads these before it will talk to the endpoint."""
    resource = client.get("/.well-known/oauth-protected-resource").json()
    assert resource["resource"] == PUBLIC_URL
    assert resource["authorization_servers"] == [PUBLIC_URL]

    server = client.get("/.well-known/oauth-authorization-server").json()
    assert server["issuer"] == PUBLIC_URL
    assert server["authorization_endpoint"] == f"{PUBLIC_URL}/authorize"
    assert server["token_endpoint"] == f"{PUBLIC_URL}/token"
    assert server["registration_endpoint"] == f"{PUBLIC_URL}/register"
    assert "S256" in server["code_challenge_methods_supported"]


def test_an_expired_access_token_stops_working(tmp_path):
    provider = oauth.SingleUserOAuth(
        public_url=PUBLIC_URL, password=PASSWORD, state_path=tmp_path / "o.json"
    )
    issued = provider._issue("client", ["read"], None)
    assert asyncio.run(provider.load_access_token(issued.access_token)) is not None
    provider._access[issued.access_token].expires_at = int(time.time()) - 1
    assert asyncio.run(provider.load_access_token(issued.access_token)) is None


def test_a_consent_request_cannot_be_replayed(tmp_path):
    provider = oauth.SingleUserOAuth(
        public_url=PUBLIC_URL, password=PASSWORD, state_path=tmp_path / "o.json"
    )
    provider._pending["r"] = oauth.PendingConsent(
        request="r",
        client_id="client",
        client_name="ChatGPT",
        redirect_uri=REDIRECT,
        state=None,
        scopes=[],
        code_challenge="challenge",
        redirect_uri_provided_explicitly=True,
        resource=None,
    )
    assert provider.approve("r", PASSWORD).startswith(REDIRECT)
    with pytest.raises(oauth.ConsentError, match="expired"):
        provider.approve("r", PASSWORD)
