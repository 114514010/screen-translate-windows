from stlxw.pipeline import Pipeline


class FakeCapture:
    def __init__(self, size=(800, 600)):
        self.size = size
        self.n = 0

    def grab(self, bbox=None):
        self.n += 1
        return self.size


class FakeOcr:
    def __init__(self, lines):
        self.lines = lines
        self.calls = 0

    def ocr(self, img):
        self.calls += 1
        return [dict(ln) for ln in self.lines]


class FakeOverlay:
    def __init__(self):
        self.shown = []
        self.hidden = 0

    def show(self, items):
        self.shown.append(list(items))

    def hide(self):
        self.hidden += 1


def make(lines, tr=None, max_lines=8):
    tr = tr or (lambda texts: ["译" + t for t in texts])
    ov = FakeOverlay()
    return Pipeline(FakeCapture(), FakeOcr(lines), tr, ov, max_lines=max_lines), ov


def test_renders_translations():
    p, ov = make([{"text": "hello world", "box": (10, 20, 200, 30), "conf": 90}])
    items = p.step()
    assert items[0]["text"] == "译hello world"
    assert ov.shown and ov.shown[-1][0]["box"] == (10, 20, 200, 30)


def test_skips_empty_translation():
    p, ov = make([{"text": "hello world", "box": (0, 0, 10, 10), "conf": 90}],
                 tr=lambda t: ["" for _ in t])
    assert p.step() == []
    assert ov.shown == []


def test_no_duplicate_render_when_same():
    p, ov = make([{"text": "same line", "box": (0, 0, 100, 20), "conf": 90}])
    p.step()
    p.step()
    assert len(ov.shown) == 1


def test_hide_when_screen_empty():
    p, ov = make([{"text": "x y", "box": (0, 0, 10, 10), "conf": 90}])
    p.step()
    p.ocr.lines = []
    p.step()
    assert ov.hidden >= 1


def test_limit_lines():
    lines = [{"text": "line %d" % i, "box": (0, i * 30, 100, 20), "conf": 90}
             for i in range(20)]
    p, _ = make(lines, max_lines=5)
    assert len(p.step()) == 5


def test_ignores_overlay_region():
    p, _ = make([{"text": "hello there", "box": (0, 0, 100, 20), "conf": 90}])
    p.step()
    # 同一位置又识别到英文（其实是自己贴的字），应当被跳过
    again = p.step()
    assert again == []
