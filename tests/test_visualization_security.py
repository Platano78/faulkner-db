"""Visualization API: no cross-origin reads, Host allow-list against DNS rebinding."""
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("falkordb")
from fastapi.testclient import TestClient  # noqa: E402

VIS = Path(__file__).resolve().parent.parent / "visualization"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.chdir(VIS)  # StaticFiles(directory="static") is relative
    monkeypatch.syspath_prepend(str(VIS))
    for mod in ("server", "api_routes"):
        sys.modules.pop(mod, None)
    import server
    # TestClient's default Host is "testserver"; use what a browser on this machine sends.
    return TestClient(server.app, base_url="http://localhost:8086")


def test_no_cors_header_for_foreign_origin(client):
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert r.status_code == 200
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


def test_cors_preflight_not_granted(client):
    r = client.options("/api/stats", headers={"Origin": "https://evil.example",
                                              "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


def test_foreign_host_header_rejected(client):
    r = client.get("/health", headers={"Host": "evil.example:8086"})
    assert r.status_code == 400


@pytest.mark.parametrize("host", ["localhost:8086", "127.0.0.1:8086"])
def test_local_host_headers_allowed(client, host):
    assert client.get("/health", headers={"Host": host}).status_code == 200


def test_allowed_hosts_env_override(monkeypatch):
    monkeypatch.setenv("VISUALIZATION_ALLOWED_HOSTS", "graph.lan")
    monkeypatch.chdir(VIS)
    monkeypatch.syspath_prepend(str(VIS))
    for mod in ("server", "api_routes"):
        sys.modules.pop(mod, None)
    import server
    c = TestClient(server.app, base_url="http://graph.lan")
    assert c.get("/health").status_code == 200
    assert c.get("/health", headers={"Host": "localhost"}).status_code == 400
