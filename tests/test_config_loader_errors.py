"""validate_connection turns every connection failure into a plain ConnectionError/RuntimeError."""
import sys
from pathlib import Path

import pytest
import redis

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config_loader import FalkorDBConfig, validate_connection  # noqa: E402

CFG = FalkorDBConfig(host="db-host.example", port=6380, password="x")


@pytest.mark.parametrize("exc, reason", [
    (redis.TimeoutError("Timeout connecting to server"), "no answer within 5 s"),
    (redis.ConnectionError("Connection refused"), "connection refused or host not found"),
])
def test_unreachable_host_is_a_plain_connection_error(monkeypatch, exc, reason):
    def ping(self):
        raise exc
    monkeypatch.setattr(redis.Redis, "ping", ping)
    with pytest.raises(ConnectionError) as e:
        validate_connection(CFG)
    assert "FAULKNER-DB CONNECTION FAILED" in str(e.value)
    assert f"db-host.example:6380 ({reason})" in str(e.value)


def test_wrong_password_is_a_plain_auth_error(monkeypatch):
    def ping(self):
        raise redis.AuthenticationError("invalid password")
    monkeypatch.setattr(redis.Redis, "ping", ping)
    with pytest.raises(RuntimeError, match="FAULKNER-DB AUTHENTICATION FAILED"):
        validate_connection(CFG)


def test_single_attempt_no_retries(monkeypatch):
    seen = {}
    real_init = redis.Redis.__init__

    def init(self, *a, **kw):
        seen.update(kw)
        real_init(self, *a, **kw)
    monkeypatch.setattr(redis.Redis, "__init__", init)
    monkeypatch.setattr(redis.Redis, "ping", lambda self: True)
    validate_connection(CFG)
    assert seen["socket_connect_timeout"] == 5
    assert seen["retry"].get_retries() == 0
