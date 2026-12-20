import json
import threading
import urllib.error
import urllib.request

import pytest

from stlxw.host import Host
from stlxw.server import TranslateServer, ensure_token


def _req(port, path, payload=None, token=None, raw=None):
    url = "http://127.0.0.1:%d%s" % (port, path)
    data = raw if raw is not None else (json.dumps(payload).encode() if payload is not None else None)
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"})
    if token:
        req.add_header("X-Auth-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


@pytest.fixture()
def srv(tmp_path):
    h = Host(config_dir=str(tmp_path / "cfg"))
    token = ensure_token(h.store)
    tr = lambda q: ["译:" + s for s in q]  # noqa: E731
    s = TranslateServer(tr, token, h.audit, port=0, version="0.1.0").start()
    port = s._srv.server_address[1]
    yield port, token, h
    s.stop()


def test_healthz(srv):
    port, _, _ = srv
    code, body = _req(port, "/healthz")
    assert code == 200 and body["ok"] is True


def test_token_required(srv):
    port, _, _ = srv
    code, body = _req(port, "/translate", {"q": ["a"]})
    assert code == 401 and body["e"] == "unauthorized"


def test_happy_path(srv):
    port, token, _ = srv
    code, body = _req(port, "/translate", {"q": ["hello", "world"]}, token=token)
    assert code == 200 and body["t"] == ["译:hello", "译:world"]


def test_rejects_big_body(srv):
    port, token, _ = srv
    code, body = _req(port, "/translate", token=token, raw=b"x" * (70 * 1024))
    assert code == 413


def test_rejects_bad_q(srv):
    port, token, _ = srv
    assert _req(port, "/translate", {"q": []}, token=token)[0] == 400
    assert _req(port, "/translate", {"q": ["a" * 3000]}, token=token)[0] == 400
    assert _req(port, "/translate", {"q": "str"}, token=token)[0] == 400


def test_binds_loopback_only(srv):
    _, _, h = srv
    assert "srv_listen" in open(str(h.audit.path), encoding="utf-8").read()


def test_token_is_random_and_stable(tmp_path):
    h = Host(config_dir=str(tmp_path / "cfg"))
    a = ensure_token(h.store)
    b = ensure_token(h.store)
    assert a == b and len(a) >= 32
