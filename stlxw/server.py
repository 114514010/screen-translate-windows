"""翻译服务（无桌面机器上的退化形态）：只绑 127.0.0.1，必须带 token。

契约：spec/schema/server-api.md
"""

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 64 * 1024
MAX_ITEMS = 64
MAX_LEN = 2000


def ensure_token(store):
    tok = store.get("server_token")
    if not tok or len(tok) < 32:
        tok = secrets.token_hex(24)
        store.set("server_token", tok)
    return tok


class _Handler(BaseHTTPRequestHandler):
    server_version = "stlxw"
    sys_version = ""
    translate = None
    token = None
    audit = None

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz":
            return self._send(200, {"ok": True, "v": getattr(self.server, "version", "0")})
        return self._send(404, {"e": "not_found"})

    def do_POST(self):
        if self.path != "/translate":
            return self._send(404, {"e": "not_found"})
        if self.headers.get("X-Auth-Token") != self.token:
            self.audit.log("srv_unauth", ok=False, peer=self.client_address[0])
            return self._send(401, {"e": "unauthorized"})
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            return self._send(413, {"e": "too_large"})
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._send(400, {"e": "bad_json"})
        q = data.get("q")
        if not isinstance(q, list) or not q or len(q) > MAX_ITEMS:
            return self._send(400, {"e": "bad_q"})
        if any(not isinstance(x, str) or len(x) > MAX_LEN for x in q):
            return self._send(400, {"e": "bad_q"})
        try:
            out = self.translate(q)
        except Exception:
            self.audit.log("srv_fail", ok=False)
            return self._send(500, {"e": "translate_failed"})
        self.audit.log("srv_ok", ok=True, up=length, down=sum(len(s) for s in out))
        return self._send(200, {"t": out})


class TranslateServer:
    def __init__(self, translate, token, audit, port=8732, host="127.0.0.1", version="0"):
        self.port = port
        self.host = host
        self.translate = translate
        self.token = token
        self.audit = audit
        self.version = version
        self._srv = None
        self._t = None

    def start(self):
        h = type("H", (_Handler,), {"translate": staticmethod(self.translate),
                                    "token": self.token, "audit": self.audit})
        self._srv = ThreadingHTTPServer((self.host, self.port), h)
        self._srv.version = self.version
        self._t = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._t.start()
        self.audit.log("srv_listen", ok=True, note="%s:%d" % (self.host, self.port))
        return self

    def stop(self):
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()
