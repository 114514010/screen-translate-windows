"""全局热键：RegisterHotKey。Ctrl+G 与 F8 都绑，不抢焦点、不需要管理员权限。

注册失败（比如组合键被别的程序占了）会回落到控制台回车触发。
"""

import sys
import threading

MOD_CONTROL = 0x0002
VK_G = 0x47
VK_F8 = 0x77
WM_HOTKEY = 0x0312


class WinHotkey:
    name = "win32"

    def __init__(self, on_toggle, audit=None):
        self.on_toggle = on_toggle
        self.audit = audit
        self._stop = threading.Event()
        self._t = None
        self.id_g = 0xB001
        self.id_f8 = 0xB002
        self.ok = False

    def start(self):
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()
        return self

    def _loop(self):
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
        except Exception:
            return
        reg = []
        if u.RegisterHotKey(None, self.id_g, MOD_CONTROL, VK_G):
            reg.append(self.id_g)
        if u.RegisterHotKey(None, self.id_f8, 0, VK_F8):
            reg.append(self.id_f8)
        self.ok = bool(reg)
        if self.audit:
            self.audit.log("hotkey_start", ok=self.ok, note="win32 x%d" % len(reg))
        if not reg:
            return
        msg = wintypes.MSG()
        try:
            while not self._stop.is_set():
                r = u.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r in (0, -1):
                    break
                if msg.message == WM_HOTKEY and msg.wParam in (self.id_g, self.id_f8):
                    self.on_toggle()
        finally:
            for i in reg:
                try:
                    u.UnregisterHotKey(None, i)
                except Exception:
                    pass

    def stop(self):
        self._stop.set()


class StdInHotkey:
    name = "stdin"

    def __init__(self, on_toggle, on_quit=None):
        self.on_toggle = on_toggle
        self.on_quit = on_quit
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()
        return self

    def _loop(self):
        while not self._stop.is_set():
            try:
                line = sys.stdin.readline()
            except Exception:
                return
            if line == "":
                return
            if line.strip().lower() in ("q", "quit", "exit"):
                if self.on_quit:
                    self.on_quit()
                return
            self.on_toggle()

    def stop(self):
        self._stop.set()


def pick(on_toggle, audit=None, prefer="win32"):
    if sys.platform == "win32" and prefer == "win32":
        return WinHotkey(on_toggle, audit=audit)
    return StdInHotkey(on_toggle)
