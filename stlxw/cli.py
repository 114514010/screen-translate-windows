"""命令行入口（Windows）：run / serve / update / rollback / terms / doctor。"""

import argparse
import os
import sys
import threading
import time

from . import HOST_API, __version__
from .host import Host, PluginError
from .updater import UpdateError, Updater, sha256_file

REPO = "114514010/screen-translate-windows"
ASSET = "stlx-windows-x64.zip"


def workdir():
    return os.environ.get("STLXW_WORKDIR") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "stlx")


def make_host():
    h = Host()
    n = h.load_external()
    if n:
        h.audit.log("plugins_external", ok=True, note=str(n))
    return h


def _ask(prompt, timeout=20):
    sys.stdout.write(prompt)
    sys.stdout.flush()
    if not sys.stdin.isatty():
        return None
    ans = []
    t = threading.Thread(target=lambda: ans.append(sys.stdin.readline()), daemon=True)
    t.start()
    t.join(timeout)
    if not ans:
        print("\n（超时，跳过）")
        return None
    return (ans[0] or "").strip().lower()


def maybe_update(host, yes=False, quiet=False):
    if os.environ.get("STLXW_NO_UPDATE") in ("1", "true", "yes"):
        return None
    up = Updater(host, REPO, ASSET, __version__)
    try:
        rel = up.check(allow_cached=True)
    except Exception as e:
        if not quiet:
            print("（更新检查失败，跳过：%s）" % str(e)[:80])
        return None
    if not rel or up.skipped(rel["version"]):
        return None
    print("发现新版本 %s（当前 %s）" % (rel["version"], __version__))
    if rel.get("notes"):
        print("更新说明：%s" % rel["notes"].splitlines()[0][:120])
    ans = "y" if yes else _ask("现在更新？[y] 更新 / [n] 跳过 / [s] 7 天内不再问: ")
    if ans in ("s", "skip"):
        up.skip(rel["version"])
        print("已记录：7 天内不再提示该版本。")
        return None
    if ans != "y":
        print("已跳过，继续使用 %s。" % __version__)
        return None
    try:
        path = up.apply(rel, workdir())
    except (UpdateError, PluginError, OSError) as e:
        host.audit.log("update_fail", ok=False, note=str(e)[:100])
        print("更新失败：%s（已保持当前版本，可 `stlxw rollback` 回滚）" % e)
        return None
    print("已更新到 %s，装到 %s；重启程序生效。" % (rel["version"], path))
    return rel["version"]


def _load_translate(host):
    from .plugins.translate import TranslatePlugin
    p = TranslatePlugin(user_terms=os.path.join(host.config_dir, "terms.txt"))
    host.register(p)
    p.start(host)
    return p


def cmd_run(args):
    host = make_host()
    maybe_update(host, yes=args.yes)
    from .capture_win import WinCapture
    from .ocr_win import OcrError, WinOcr, available
    from .overlay_win import Overlay
    from .pipeline import Pipeline

    tr = _load_translate(host)
    if tr.backend is None:
        print("提示：没有可用的翻译引擎（本地模型未装 / 未配置服务），当前只显示术语对照。")
        print("装模型：python -m pip install argostranslate 后跑 tools/install-mt.py")
    if not available():
        print("系统 OCR 不可用：缺 winsdk。装一下：python -m pip install winsdk")
        return 2
    cap = WinCapture()
    try:
        img = cap.grab()
    except Exception as e:
        print("截屏失败：%s" % e)
        return 2
    ocr = WinOcr(lang=args.lang)
    overlay = Overlay(size=img.size, max_boxes=args.max_lines)
    pipe = Pipeline(cap, ocr, tr.translate, overlay,
                    interval=args.interval, max_lines=args.max_lines)

    running = threading.Event()
    running.set()

    def on_toggle():
        if running.is_set():
            running.clear()
            overlay.hide()
            overlay.note("已暂停 · Ctrl+G / F8 恢复")
        else:
            running.set()
            overlay.note("识屏翻译中")

    def worker():
        while True:
            if not running.wait():
                break
            try:
                items = pipe.step()
                # 用户选的策略：内容滚到顶就直接关掉覆盖层
                if args.close_at_top and items:
                    top = min(it["box"][1] for it in items)
                    if top <= 4:
                        running.clear()
                        overlay.hide()
                        overlay.note("已到顶，覆盖层关闭 · Ctrl+G / F8 重新开始")
                        continue
            except OcrError as e:
                overlay.note("识别失败：%s" % str(e)[:40])
                time.sleep(1.5)
            except Exception as e:
                host.audit.log("run_fail", ok=False, note=str(e)[:100])
                overlay.note("出错了：%s" % str(e)[:40])
                time.sleep(1.0)
            time.sleep(args.interval)

    threading.Thread(target=worker, daemon=True).start()

    from .hotkey_win import pick
    hk = pick(on_toggle, audit=host.audit, prefer=args.hotkey)
    hk.start()
    if getattr(hk, "ok", False):
        overlay.note("识屏翻译中 · Ctrl+G 或 F8 开/关")
    else:
        print("全局热键没注册上（可能被占用），改用窗口里按 Ctrl+G，或控制台回车。")
        overlay.note("识屏翻译中 · 回车开/关")
        threading.Thread(target=lambda: [on_toggle() for _ in iter(sys.stdin.readline, "")],
                         daemon=True).start()
    try:
        overlay.run()
    except KeyboardInterrupt:
        pass
    finally:
        running.clear()
        cap.close()
        host.stop_all()
    return 0


def cmd_serve(args):
    host = make_host()
    maybe_update(host, yes=args.yes)
    from .server import TranslateServer, ensure_token
    tr = _load_translate(host)
    if tr.backend is None:
        print("警告：没有翻译引擎，服务只能返回术语对照。")
    token = ensure_token(host.store)
    srv = TranslateServer(tr.translate, token, host.audit, port=args.port,
                          version=__version__).start()
    print("监听 http://127.0.0.1:%d   token=%s" % (args.port, token))
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        srv.stop()
    return 0


def cmd_update(args):
    host = make_host()
    up = Updater(host, REPO, ASSET, __version__)
    rel = up.check()
    if not rel:
        print("已是最新（%s）。" % __version__)
        return 0
    print("可用版本 %s / %s" % (rel["version"], rel["url"]))
    if not args.yes and _ask("现在更新？[y/n]: ", timeout=30) != "y":
        return 0
    path = up.apply(rel, workdir())
    print("已更新到 %s：%s" % (rel["version"], path))
    return 0


def cmd_rollback(args):
    host = make_host()
    up = Updater(host, REPO, ASSET, __version__)
    try:
        path = up.rollback(workdir())
    except UpdateError as e:
        print("回滚失败：%s" % e)
        return 1
    print("已回滚到 %s；重启程序生效。" % path)
    return 0


def cmd_terms(args):
    host = make_host()
    user = os.path.join(host.config_dir, "terms.txt")
    from . import glossary as G
    data = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "terms.txt")
    if args.add:
        line = args.add.strip()
        if "=>" not in line:
            print("写法：术语 => 译法 | 常见错译1, 常见错译2 @@ 语境正则")
            return 2
        os.makedirs(os.path.dirname(user), exist_ok=True)
        with open(user, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print("已加入：%s" % line)
        return 0
    print("内置 %d 条；自建 %s；合计生效 %d 条" % (
        len(G.load(data)), "有" if os.path.exists(user) else "无",
        len(G.load(data, user))))
    return 0


def cmd_doctor(args):
    from . import glossary as G
    print("stlxw %s   hostApi %s" % (__version__, HOST_API))
    print("平台: %s" % sys.platform)
    data = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "terms.txt")
    try:
        print("术语表: %d 条 sha256=%s" % (len(G.load(data)), sha256_file(data)[:16]))
    except OSError:
        print("术语表: 缺失")
    try:
        from .ocr_win import available
        print("系统 OCR(winsdk): %s" % ("有" if available() else "无"))
    except Exception as e:
        print("系统 OCR: %s" % e)
    try:
        import dxcam  # noqa: F401
        print("DXGI 抓屏(dxcam): 有")
    except Exception:
        print("DXGI 抓屏(dxcam): 无（回落 GDI，帧率低一些）")
    try:
        from .plugins.translate import ArgosBackend
        ArgosBackend()._load()
        print("本地翻译模型: 有（argos en→zh）")
    except Exception:
        print("本地翻译模型: 无（python -m pip install argostranslate 后跑 tools/install-mt.py）")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="stlxw", description="识屏翻译宿主（Windows）")
    ap.add_argument("-V", "--version", action="version", version="stlxw " + __version__)
    sub = ap.add_subparsers(dest="cmd")

    r = sub.add_parser("run", help="识屏翻译")
    r.add_argument("--interval", type=float, default=0.7)
    r.add_argument("--max-lines", type=int, default=8)
    r.add_argument("--lang", default="en-US")
    r.add_argument("--hotkey", choices=["win32", "stdin"], default="win32")
    r.add_argument("--close-at-top", dest="close_at_top", action="store_true", default=True)
    r.add_argument("--keep-at-top", dest="close_at_top", action="store_false")
    r.add_argument("--yes", action="store_true")

    s = sub.add_parser("serve", help="只做翻译服务")
    s.add_argument("--port", type=int, default=8733)
    s.add_argument("--yes", action="store_true")

    u = sub.add_parser("update", help="检查并更新")
    u.add_argument("--yes", action="store_true")
    sub.add_parser("rollback", help="回滚上一版")
    t = sub.add_parser("terms", help="看/加术语")
    t.add_argument("--add", default="")
    sub.add_parser("doctor", help="环境自检")

    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 0
    return {"run": cmd_run, "serve": cmd_serve, "update": cmd_update,
            "rollback": cmd_rollback, "terms": cmd_terms,
            "doctor": cmd_doctor}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
