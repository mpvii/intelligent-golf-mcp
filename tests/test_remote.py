"""The HTTP face: the bearer gate, and an MCP handshake over real HTTP.

The point of these tests is that a hosted client — something that cannot spawn a
process, like the ChatGPT app — can reach the tools with nothing but a URL and a
token. The Streamable HTTP app is exercised through Starlette's TestClient, which
runs the session manager's lifespan the same way uvicorn does.
"""

from __future__ import annotations

import json

import pytest
from starlette.testclient import TestClient

from intelligent_golf_mcp import remote

TOKEN = "test-token-0123456789abcdef"
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "0"},
    },
}
HEADERS = {
    "accept": "application/json, text/event-stream",
    "content-type": "application/json",
}


def _auth(token: str = TOKEN) -> dict[str, str]:
    return {**HEADERS, "authorization": f"Bearer {token}"}


def _rpc(client: TestClient, payload: dict, headers: dict | None = None) -> dict:
    response = client.post("/mcp", json=payload, headers=headers or _auth())
    assert response.status_code == 200, response.text
    for line in response.text.splitlines():
        if line.startswith("data: "):
            return json.loads(line[len("data: ") :])
    raise AssertionError(f"no data frame in {response.text!r}")


@pytest.fixture
def client():
    app = remote.build_app(token=TOKEN)
    with TestClient(app) as test_client:
        yield test_client


def test_a_request_without_the_token_is_refused(client):
    assert client.post("/mcp", json=INITIALIZE, headers=HEADERS).status_code == 401


def test_a_wrong_token_is_refused(client):
    assert client.post("/mcp", json=INITIALIZE, headers=_auth("not-the-token")).status_code == 401


def test_a_non_bearer_scheme_is_refused(client):
    headers = {**HEADERS, "authorization": f"Basic {TOKEN}"}
    assert client.post("/mcp", json=INITIALIZE, headers=headers).status_code == 401


def test_the_token_handshake_and_tool_list_work_over_http(client):
    result = _rpc(client, INITIALIZE)["result"]
    assert result["serverInfo"]["name"] or result["capabilities"]

    listed = _rpc(client, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {tool["name"] for tool in listed["result"]["tools"]}
    assert {"ig_status", "ig_handicap", "ig_tee_times"} <= names


def test_stateless_means_no_session_handshake(client):
    """A fresh POST with no prior initialize and no session id still works."""
    listed = _rpc(client, {"jsonrpc": "2.0", "id": 9, "method": "tools/list"})
    assert listed["result"]["tools"]


def test_token_from_env_reads_ig_http_token(monkeypatch):
    monkeypatch.setenv(remote.TOKEN_ENV, "  spaced-token-value  ")
    assert remote.token_from_env() == "spaced-token-value"
    monkeypatch.delenv(remote.TOKEN_ENV)
    assert remote.token_from_env() == ""


def test_serve_refuses_a_public_bind_without_a_token(monkeypatch):
    monkeypatch.delenv(remote.TOKEN_ENV, raising=False)
    with pytest.raises(remote.RemoteError, match="without a secret"):
        remote.serve(host="0.0.0.0")


def test_serve_refuses_a_token_too_short_to_be_a_secret(monkeypatch):
    monkeypatch.setenv(remote.TOKEN_ENV, "short")
    with pytest.raises(remote.RemoteError, match="too short"):
        remote.serve(host="127.0.0.1")
