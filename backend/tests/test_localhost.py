import pytest

from app import config as cfg
from app.config import Config, UnsafeBindError, assert_localhost
from app.main import create_app


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.10", "example.com", ""])
def test_refuses_non_loopback(host):
    with pytest.raises(UnsafeBindError):
        assert_localhost(host)


def test_env_override_cannot_open_to_network(monkeypatch):
    monkeypatch.setenv("MEMORY_ENGINE_HOST", "0.0.0.0")
    with pytest.raises(UnsafeBindError):
        cfg.load_config()


def test_create_app_refuses_unsafe_config(tmp_path):
    with pytest.raises(UnsafeBindError):
        create_app(Config(home=tmp_path, host="0.0.0.0"))


def test_run_binds_127_0_0_1(monkeypatch, tmp_path):
    monkeypatch.setenv("MEMORY_ENGINE_HOME", str(tmp_path))
    seen = {}
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(kw))
    from app.main import run

    run()
    assert seen["host"] == "127.0.0.1"


def test_default_config_is_localhost(tmp_path):
    assert Config(home=tmp_path).host == "127.0.0.1"


def test_foreign_host_and_origin_rejected(app_env):
    client, _, _ = app_env
    assert client.get("/api/auth/status").status_code == 200
    assert client.get("/api/auth/status", headers={"Host": "evil.example"}).status_code == 403
    assert (
        client.post("/api/auth/unlock", json={"passphrase": "x"}, headers={"Origin": "http://evil.example"}).status_code
        == 403
    )


def test_security_headers(app_env):
    client, _, _ = app_env
    r = client.get("/api/auth/status")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"
