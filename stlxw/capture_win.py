"""Windows 截屏：优先 Desktop Duplication（dxcam，帧率高），失败回落 GDI（PIL）。"""

import time

try:
    from PIL import Image, ImageGrab
except ImportError:  # pragma: no cover
    Image = None
    ImageGrab = None


class CaptureError(Exception):
    pass


class WinCapture:
    def __init__(self, region=None, prefer="auto"):
        self.region = region          # (left, top, right, bottom)
        self.prefer = prefer
        self._cam = None
        self._break = 0

    def _dx(self):
        if self._cam is not None:
            return self._cam
        if self.prefer == "gdi":
            return None
        try:
            import dxcam
        except Exception:
            return None
        try:
            self._cam = dxcam.create(output_color="RGB")
        except Exception:
            self._cam = None
        return self._cam

    def grab(self):
        cam = self._dx()
        if cam is not None:
            for _ in range(2):
                frame = cam.grab(region=self.region)
                if frame is not None:
                    return Image.fromarray(frame)
                time.sleep(0.05)
        return self._gdi()

    def _gdi(self):
        if ImageGrab is None:
            raise CaptureError("既没有 dxcam 也没有 Pillow，无法截屏")
        try:
            img = ImageGrab.grab(bbox=self.region, all_screens=True)
        except Exception as e:
            raise CaptureError("截屏失败：%s" % e)
        if img.mode != "RGB":
            img = img.convert("RGB")
        return img

    def close(self):
        if self._cam is not None:
            try:
                self._cam.release()
            except Exception:
                pass
            self._cam = None
