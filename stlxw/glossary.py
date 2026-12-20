"""术语表：与安卓端/浏览器插件共用同一份写法和语义。

    原文 => 译法 | 常见错译1, 错译2 @@ 语境正则

语境正则存在时，只有原文匹配该正则才认定命中（例：transformer 只在
self-attention/encoder 等语境里译 Transformer，电力语境不命中）。
"""

import re

MAX_BYTES = 512 * 1024
MAX_LINES = 4000
MAX_LINE = 400
MAX_TERM = 120

_LINE = re.compile(r"^(.+?)\s*(?:=>|=|→)\s*([^|@]+?)\s*(?:\|([^@]*))?(?:@@\s*(.*))?$")


class Term:
    __slots__ = ("en", "zh", "alt", "guard", "pattern")

    def __init__(self, en, zh, alt, guard, pattern):
        self.en = en
        self.zh = zh
        self.alt = alt
        self.guard = guard
        self.pattern = pattern


def _build_pattern(term):
    s = term.strip()
    s = re.sub(r"([.*+?^${}()|\[\]\\])", r"\\\1", s)
    s = re.sub(r"\s+", r"\\s+", s)
    return re.compile(r"(?<![A-Za-z0-9])" + s +
                      r"(?:e?s|e?d|ing|ions?)?(?![A-Za-z0-9])", re.I)


def parse(text):
    out, seen, n = [], {}, 0
    for raw in text.splitlines():
        if n >= MAX_LINES:
            break
        if len(raw) > MAX_LINE:
            continue
        n += 1
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            continue
        en, zh = m.group(1).strip(), m.group(2).strip()
        if not en or not zh or len(en) > MAX_TERM or len(zh) > MAX_TERM:
            continue
        alt = [a.strip() for a in (m.group(3) or "").split(",") if a.strip()]
        g = (m.group(4) or "").strip()
        guard = None
        if g:
            try:
                guard = re.compile(g, re.I)
            except re.error:
                guard = None
        t = Term(en, zh, alt, guard, _build_pattern(en))
        key = en.lower()
        if key in seen:
            out[seen[key]] = t
        else:
            seen[key] = len(out)
            out.append(t)
    return out


def load(path, extra_path=None):
    buf = ""
    try:
        with open(path, "rb") as f:
            buf = f.read(MAX_BYTES).decode("utf-8", "replace")
    except OSError:
        pass
    if extra_path:
        try:
            with open(extra_path, "rb") as f:
                buf += "\n" + f.read(MAX_BYTES).decode("utf-8", "replace")
        except OSError:
            pass
    return parse(buf)


def match(source, terms):
    if not source:
        return []
    out = []
    for t in terms:
        if t.pattern.search(source) and (t.guard is None or t.guard.search(source)):
            out.append(t)
    return out


def correct(text, matched):
    """译后校正：把常见错译替换成规范译法，返回 (新文本, 命中数, 术语数)。"""
    out, hit = text, 0
    for t in matched:
        replaced = False
        for bad in t.alt:
            if bad and bad in out:
                out = out.replace(bad, t.zh)
                replaced = True
        if replaced or t.zh in out:
            hit += 1
    return out, hit, len(matched)
