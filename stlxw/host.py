"""宿主：插件加载、能力注册、审计、配置、HTTP。"""

import importlib
import json
import os
import urllib.error
import urllib.request

from . import HOST_API, __version__
from .audit import Audit

MAX_RESP = 64 * 1024


class PluginError(Exception):
    pass


class Plugin:
    """插件基类：宿主只认这套接口，不认识具体插件。"""

    id = "abstract"
    version = "0.0.0"
    capabilities = ()
    priority = 0

    def start(self, host):
        raise NotImplementedError

    def stop(self):
        pass


class Store:
    """极简 KV：JSON 文件，0600。"""

    def __init__(self, path):
        self.path = path
        self._data = {}
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        try:
            with open(path, encoding="utf-8") as f:
                self._data = json.load(f)
        except (OSError, ValueError):
            self._data = {}

    def get(self, key, default=None):
        return self._data.get(key, default)

    def set(self, key, value):
        self._data[key] = value
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)


class Http:
    """不带跟随重定向、有超时与体积上限的 HTTP 客户端。"""

    def request(self, url, data=None, headers=None, timeout=8):
        req = urllib.request.Request(url, data=data, headers=headers or {})
        opener = urllib.request.build_opener(_NoRedirect)
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read(MAX_RESP + 1)
            if len(body) > MAX_RESP:
                raise PluginError("响应超过 64KB")
            return resp.status, body

    def get_json(self, url, headers=None, timeout=8):
        status, body = self.request(url, headers=headers, timeout=timeout)
        if status != 200:
            raise PluginError("HTTP %d" % status)
        return json.loads(body.decode("utf-8"))

    def download(self, url, dest, max_bytes=200 * 1024 * 1024, timeout=60):
        """流式下载到 dest，超限即中止。只允许 https + 白名单域名的跳转链。"""
        if not _host_ok(url):
            raise PluginError("下载地址不在允许范围：%s" % url)
        opener = urllib.request.build_opener(_SafeRedirect)
        req = urllib.request.Request(url, headers={"User-Agent": "stlxw-updater"})
        got = 0
        with opener.open(req, timeout=timeout) as resp, open(dest, "wb") as f:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                got += len(chunk)
                if got > max_bytes:
                    f.close()
                    os.unlink(dest)
                    raise PluginError("下载体积超限")
                f.write(chunk)
        return got

    def post_json(self, url, payload, headers=None, timeout=15):
        data = json.dumps(payload).encode("utf-8")
        h = {"Content-Type": "application/json"}
        h.update(headers or {})
        status, body = self.request(url, data=data, headers=h, timeout=timeout)
        if status != 200:
            raise PluginError("HTTP %d" % status)
        return json.loads(body.decode("utf-8"))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


ALLOW_HOSTS = ("github.com", "api.github.com", "objects.githubusercontent.com",
               "github-releases.githubusercontent.com", "codeload.github.com")


def _host_ok(url):
    from urllib.parse import urlparse
    u = urlparse(url)
    return u.scheme == "https" and (u.hostname or "") in ALLOW_HOSTS


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """只跟随 https 且落在白名单域名上的跳转（GitHub 资产会跳到 objects.*）。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _host_ok(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def parse_host_api(v):
    try:
        major, minor = str(v).split(".")[:2]
        return int(major), int(minor)
    except (ValueError, AttributeError):
        return None


class Host:
    def __init__(self, config_dir=None, audit_path=None):
        base = config_dir or os.path.expanduser("~/.config/stlxw")
        self.config_dir = base
        os.makedirs(base, exist_ok=True)
        self.store = Store(os.path.join(base, "config.json"))
        self.audit = Audit(audit_path or os.path.join(base, "audit.jsonl"))
        self.http = Http()
        self.version = __version__
        self.host_api = HOST_API
        self.plugins = []          # 已加载实例
        self._caps = {}            # capability -> [instance]
        self._started = []

    # ---- 加载 ----
    def register(self, plugin):
        api = parse_host_api(getattr(plugin, "host_api", None) or HOST_API)
        want = parse_host_api(HOST_API)
        if api is None or want is None:
            raise PluginError("hostApi 格式不对：%r" % getattr(plugin, "host_api", None))
        if api[0] != want[0]:
            self.audit.log("plugin_incompatible", ok=False, note=plugin.id)
            raise PluginError("hostApi %d.x 与宿主 %d.x 不兼容" % (api[0], want[0]))
        if api[1] > want[1]:
            raise PluginError("hostApi 小版本高于宿主：%s" % plugin.id)
        if any(p.id == plugin.id for p in self.plugins):
            self.audit.log("plugin_conflict", ok=False, note=plugin.id)
            return False
        self.plugins.append(plugin)
        for cap in plugin.capabilities:
            self._caps.setdefault(cap, []).append(plugin)
        return True

    REQUIRED = ("id", "version", "hostApi", "entry", "capabilities")

    def load_manifest(self, manifest):
        """按 plugin.json 加载（外部插件）。entry = 模块:类"""
        missing = [k for k in self.REQUIRED if not manifest.get(k)]
        if missing:
            raise PluginError("plugin.json 缺字段：%s" % ",".join(missing))
        caps = manifest["capabilities"]
        if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
            raise PluginError("capabilities 必须是字符串数组")
        mod_name, _, cls_name = manifest["entry"].partition(":")
        if not mod_name or not cls_name:
            raise PluginError("entry 应为 模块:类")
        mod = importlib.import_module(mod_name)
        cls = getattr(mod, cls_name)
        inst = cls()
        expected = manifest["id"]
        if getattr(inst, "id", None) != expected:
            raise PluginError("manifest id 与插件 id 不一致：%s" % expected)
        return self.register(inst)

    def load_external(self, plugins_dir=None):
        d = plugins_dir or os.path.join(self.config_dir, "plugins")
        if not os.path.isdir(d):
            return 0
        n = 0
        for name in sorted(os.listdir(d)):
            mf = os.path.join(d, name, "plugin.json")
            if not os.path.isfile(mf):
                continue
            try:
                with open(mf, encoding="utf-8") as f:
                    manifest = json.load(f)
                if self.load_manifest(manifest):
                    n += 1
            except Exception as e:  # 单个插件坏掉不影响其它
                self.audit.log("plugin_load_fail", ok=False, note="%s: %s" % (name, e))
        return n

    # ---- 能力 ----
    def capability(self, name,
                   preferred=None):
        items = self._caps.get(name) or []
        if preferred:
            for p in items:
                if p.id == preferred:
                    return p
            return None
        if not items:
            return None
        return sorted(items, key=lambda p: -getattr(p, "priority", 0))[0]

    def capabilities(self):
        return {k: [p.id for p in v] for k, v in self._caps.items()}

    # ---- 生命周期 ----
    def start_all(self):
        for p in list(self.plugins):
            try:
                p.start(self)
                self._started.append(p)
                self.audit.log("plugin_start", ok=True, note=p.id)
            except Exception as e:
                self.audit.log("plugin_start_fail", ok=False, note="%s: %s" % (p.id, e))

    def stop_all(self):
        for p in reversed(self._started):
            try:
                p.stop()
            except Exception:
                pass
        self._started = []
