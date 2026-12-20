"""只在 Windows 上跑的运行期验收：系统 OCR、抓屏、覆盖层、整程序。

CI 里用 windows-latest，本地开发机上不是 Windows 就跳过。
"""

import os
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="只在 Windows 上跑")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_system_ocr_available():
    from stlxw.ocr_win import available
    assert available(), "缺 winsdk：python -m pip install winsdk"


def test_capture_returns_real_pixels():
    from stlxw.capture_win import WinCapture
    cap = WinCapture(prefer="gdi")
    try:
        img = cap.grab()
        assert img.size[0] > 100 and img.size[1] > 100
        extrema = img.convert("L").getextrema()
        assert extrema[1] > 20, "整屏全黑，抓屏没拿到画面"
    finally:
        cap.close()


def test_ocr_reads_text_from_image():
    from PIL import Image, ImageDraw
    from stlxw.ocr_win import WinOcr
    img = Image.new("RGB", (900, 120), "white")
    ImageDraw.Draw(img).text((20, 30), "Attention mechanism is the key idea",
                             fill="black")
    lines = WinOcr().ocr(img)
    joined = " ".join(l["text"] for l in lines).lower()
    assert "attention" in joined, joined[:200]


def test_full_app_runs():
    env = dict(os.environ, STLXW_NO_UPDATE="1",
               STLXW_WORKDIR=os.path.join(os.environ.get("TEMP", "."), "stlxw-test"))
    p = subprocess.Popen([sys.executable, "-m", "stlxw", "run", "--interval", "1",
                          "--hotkey", "stdin"], cwd=ROOT, env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    time.sleep(12)
    alive = p.poll() is None
    out = ""
    if not alive:
        out = p.stdout.read() or ""
    p.terminate()
    assert alive, "程序启动后退出：\n%s" % out[:800]
