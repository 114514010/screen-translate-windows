"""Windows 系统 OCR：Windows.Media.Ocr（系统自带、离线、零模型）。

不装任何东西；中文语言包没装也无所谓——我们只要识别英文（en-US 是系统必带）。
"""

import asyncio
import io

from PIL import Image


class OcrError(Exception):
    pass


def available():
    try:
        import winsdk.windows.media.ocr  # noqa: F401
        return True
    except Exception:
        return False


class WinOcr:
    def __init__(self, lang="en-US", min_len=2):
        self.lang = lang
        self.min_len = min_len
        self._engine = None

    def _get_engine(self):
        if self._engine is not None:
            return self._engine
        from winsdk.windows.globalization import Language
        from winsdk.windows.media.ocr import OcrEngine
        lang = Language(self.lang)
        if not OcrEngine.is_language_supported(lang):
            raise OcrError("系统没装 %s 的 OCR 语言包（可选：设置→时间和语言→语言→添加语言包）"
                           % self.lang)
        self._engine = OcrEngine.try_create_from_language(lang)
        if self._engine is None:
            raise OcrError("系统 OCR 引擎初始化失败")
        return self._engine

    def ocr(self, img):
        """返回 [{'text','box':(x,y,w,h),'conf'}]，按行从上到下。"""
        if not isinstance(img, Image.Image):
            raise OcrError("需要 PIL 图像")
        buf = io.BytesIO()
        img.save(buf, "PNG")
        try:
            return asyncio.run(self._ocr_async(buf.getvalue()))
        except OcrError:
            raise
        except Exception as e:
            raise OcrError("系统 OCR 失败：%s" % e)

    async def _ocr_async(self, png):
        from winsdk.windows.graphics.imaging import BitmapDecoder
        from winsdk.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream.get_output_stream_at(0))
        writer.write_bytes(png)
        await writer.store_async()
        await writer.flush_async()
        writer.detach_stream()
        stream.seek(0)

        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        result = await self._get_engine().recognize_async(bitmap)

        out = []
        for line in result.lines:
            words = [(w.text, w.bounding_rect) for w in line.words]
            if not words:
                continue
            text = " ".join(w for w, _ in words).strip()
            if len(text) < self.min_len or not any(c.isalpha() for c in text):
                continue
            l = min(r.x for _, r in words)
            t = min(r.y for _, r in words)
            r_ = max(r.x + r.width for _, r in words)
            b_ = max(r.y + r.height for _, r in words)
            out.append({"text": text,
                        "box": (int(l), int(t), int(r_ - l), int(b_ - t)),
                        "conf": 0.0})
        out.sort(key=lambda d: (d["box"][1], d["box"][0]))
        return out
