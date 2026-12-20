"""审计日志：只记元数据，从不记录被翻译的原文/译文。"""

import json
import os
import threading
import time

MAX_BYTES = 256 * 1024


class Audit:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

    def log(self, ev, ok=True, note=None, peer=None, up=0, down=0, ms=0):
        rec = {"ts": int(time.time() * 1000), "end": "windows", "ev": ev,
               "plugin": "host", "ok": bool(ok)}
        if peer:
            rec["peer"] = str(peer)[:64]
        if up > 0:
            rec["up"] = int(up)
        if down > 0:
            rec["down"] = int(down)
        if ms > 0:
            rec["ms"] = int(ms)
        if note:
            rec["note"] = str(note)[:120]
        with self._lock:
            try:
                if os.path.exists(self.path) and os.path.getsize(self.path) > MAX_BYTES:
                    bak = self.path + ".1"
                    if os.path.exists(bak):
                        os.unlink(bak)
                    os.replace(self.path, bak)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except OSError:
                pass
