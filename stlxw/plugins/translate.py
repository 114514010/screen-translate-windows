"""翻译插件：本地优先，三层回落。

1. service —— 自建/局域网兼容服务（schema/server-api.md）
2. argos   —— 本地离线模型（CTranslate2 int8，CPU 可跑，无需显卡）
3. glossary —— 只剩术语对照（没装模型时的降级，不假装翻译）

术语处理用「约束翻译」：命中的术语先换成 {0}{1} 占位符再送模型，译完把规范
译法填回去。微型模型对术语的译法极不稳定（man-in-the-middle 会译成“人参”），
占位符法能保证术语一定正确，也避免模型把术语拆坏。
"""

import os
import re
from collections import OrderedDict

from .. import glossary as G
from ..host import Plugin

STYLES = {
    "brace": ("{%d}", re.compile(r"\{\s*(\d+)\s*\}")),
    "bracket": ("[[%d]]", re.compile(r"\[\[\s*(\d+)\s*\]\]")),
}


class Lru:
    def __init__(self, cap=2000):
        self.cap = cap
        self.d = OrderedDict()

    def get(self, k):
        if k in self.d:
            self.d.move_to_end(k)
            return self.d[k]
        return None

    def put(self, k, v):
        self.d[k] = v
        self.d.move_to_end(k)
        if len(self.d) > self.cap:
            self.d.popitem(last=False)


class ServiceBackend:
    name = "service"

    def __init__(self, http, url, token):
        self.http = http
        self.url = url.rstrip("/")
        self.token = token

    def translate(self, texts, target="zh"):
        out = []
        for i in range(0, len(texts), 16):
            chunk = texts[i:i + 16]
            data = self.http.post_json(self.url + "/translate",
                                       {"q": chunk, "target": target},
                                       headers={"X-Auth-Token": self.token})
            got = data.get("t") or []
            if len(got) != len(chunk):
                raise RuntimeError("服务返回条数不匹配")
            out.extend(got)
        return out


class ArgosBackend:
    name = "argos"

    def __init__(self):
        self._t = None

    def _load(self):
        import argostranslate.translate as T
        langs = {l.code: l for l in T.get_installed_languages()}
        if "en" not in langs or "zh" not in langs:
            raise RuntimeError("未安装 en→zh 模型")
        self._t = langs["en"].get_translation(langs["zh"])
        if self._t is None:
            raise RuntimeError("未安装 en→zh 模型")

    def translate(self, texts, target="zh"):
        if self._t is None:
            self._load()
        return [self._t.translate(t) for t in texts]


def mask_terms(text, matched, style="brace"):
    """把命中的术语换成 {n}，返回 (被替换后的文本, [按序的术语])。"""
    fmt = STYLES[style][0]
    used = []
    out = text
    for t in sorted(matched, key=lambda x: -len(x.en)):
        def _sub(_m, term=t):
            idx = len(used)
            used.append(term)
            return fmt % idx
        out = t.pattern.sub(_sub, out)
    return out, used


def restore(text, used, style="brace"):
    hit = [False] * len(used)

    def _sub(m):
        i = int(m.group(1))
        if i >= len(used):
            return m.group(0)
        hit[i] = True
        return used[i].zh

    out = STYLES[style][1].sub(_sub, text)
    return out, all(hit)


class TranslatePlugin(Plugin):
    id = "translate"
    version = "0.1.0"
    capabilities = ("translate",)
    priority = 10
    host_api = "1.0"

    def __init__(self, terms_path=None, user_terms=None):
        self.terms_path = terms_path
        self.user_terms = user_terms
        self.terms = []
        self.backend = None
        self.cache = Lru()
        self.stats = {"hit": 0, "miss": 0, "err": 0, "masked": 0, "unmasked_fallback": 0}

    def start(self, host):
        self.host = host
        data = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "terms.txt")
        self.terms = G.load(self.terms_path or data, self.user_terms)
        self.backend = self._pick(host)

    def _pick(self, host):
        url = host.store.get("server_url")
        token = host.store.get("server_token")
        if url and token:
            return ServiceBackend(host.http, url, token)
        try:
            b = ArgosBackend()
            b._load()
            return b
        except Exception:
            return None

    # ---- 对外 ----
    def translate(self, texts):
        key_prefix = str(len(self.terms))
        out = [None] * len(texts)
        todo = []
        for i, t in enumerate(texts):
            c = self.cache.get((key_prefix, t))
            if c is not None:
                self.stats["hit"] += 1
                out[i] = c
            else:
                todo.append(i)
        if todo and not self.backend:
            for i in todo:
                out[i] = self._degraded(G.match(texts[i], self.terms))
            return out
        if todo:
            retry_idx = []
            for i in todo:
                matched = G.match(texts[i], self.terms)
                zh = self._constrained(texts[i], matched) if matched else None
                if zh:
                    self.stats["masked"] += 1
                    out[i] = zh
                    continue
                if matched:
                    retry_idx.append(i)     # 占位符被模型吃掉，退回普通翻译+错译校正
                    self.stats["unmasked_fallback"] += 1
                    continue
                out[i] = None
            plain_idx = [i for i in todo if out[i] is None]
            if plain_idx:
                try:
                    got = self.backend.translate([texts[i] for i in plain_idx])
                    self.stats["miss"] += len(plain_idx)
                except Exception:
                    self.stats["err"] += 1
                    got = ["" for _ in plain_idx]
                for i, zh in zip(plain_idx, got):
                    out[i] = (zh or "").strip()
            if retry_idx:
                try:
                    got = self.backend.translate([texts[i] for i in retry_idx])
                except Exception:
                    self.stats["err"] += 1
                    got = ["" for _ in retry_idx]
                for i, zh in zip(retry_idx, got):
                    matched = G.match(texts[i], self.terms)
                    fixed, _, _ = G.correct(zh or "", matched)
                    out[i] = fixed.strip()
        for i, i2 in ((i, i) for i in range(len(texts))):
            v = out[i]
            if v and self.backend:
                self.cache.put((key_prefix, texts[i]), v)
        return out

    def _constrained(self, text, matched):
        """术语约束翻译：先 {0} 后 [[0]]，两种占位符都试，模型吃不掉才放弃。"""
        for style in ("brace", "bracket"):
            masked, used = mask_terms(text, matched, style)
            if not used:
                return None
            try:
                got = self.backend.translate([masked])
            except Exception:
                self.stats["err"] += 1
                return None
            if not got or not got[0]:
                continue
            fixed, ok = restore(got[0], used, style)
            if ok:
                return fixed.strip()
        return None

    @staticmethod
    def _degraded(matched):
        if not matched:
            return ""
        shown = matched[:4]
        return "术语：" + "；".join("%s→%s" % (t.en, t.zh) for t in shown)

    def stop(self):
        pass
