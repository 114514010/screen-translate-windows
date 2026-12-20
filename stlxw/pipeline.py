"""识屏→识别→翻译→原位贴字 的一轮流水线。"""

import time


def _overlap(a, b, thresh=0.55):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x0, y0 = max(ax, bx), max(ay, by)
    x1, y1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    small = min(aw * ah, bw * bh) or 1
    return inter / small


class Pipeline:
    def __init__(self, capture, ocr, translate, overlay, interval=0.9,
                 max_lines=8, min_len=2):
        self.capture = capture
        self.ocr = ocr
        self.translate = translate
        self.overlay = overlay
        self.interval = interval
        self.max_lines = max_lines
        self.min_len = min_len
        self.last_key = None
        self.last_boxes = []
        self.stats = {"rounds": 0, "ocr_ms": 0, "mt_ms": 0, "lines": 0}

    def step(self):
        t0 = time.time()
        img = self.capture.grab()
        lines = self.ocr.ocr(img)
        t1 = time.time()
        lines = [ln for ln in lines if len(ln["text"]) >= self.min_len]
        # 跳过盖在自己译文上的框（避免自我识别）
        if self.last_boxes:
            lines = [ln for ln in lines
                     if not any(_overlap(ln["box"], b) > 0.55 for b in self.last_boxes)]
        lines = lines[:self.max_lines]
        if not lines:
            if self.last_key is not None:
                self.overlay.hide()
                self.last_key = None
                self.last_boxes = []
            return []
        texts = [ln["text"] for ln in lines]
        out = self.translate(texts)
        t2 = time.time()
        items = []
        for ln, zh in zip(lines, out):
            if not zh:
                continue
            items.append({"box": ln["box"], "text": zh})
        key = tuple((it["text"], it["box"]) for it in items)
        if not items:
            if self.last_key is not None:
                self.overlay.hide()
                self.last_key = None
                self.last_boxes = []
        elif key != self.last_key:
            self.overlay.show(items)
            self.last_key = key
            self.last_boxes = [it["box"] for it in items]
        self.stats["rounds"] += 1
        self.stats["lines"] += len(items)
        self.stats["ocr_ms"] = int((t1 - t0) * 1000)
        self.stats["mt_ms"] = int((t2 - t1) * 1000)
        return items

    def run(self, is_running, on_error=None):
        while is_running():
            try:
                self.step()
            except Exception as e:  # 单帧失败不终止
                if on_error:
                    on_error(e)
            time.sleep(self.interval)
        self.overlay.hide()
