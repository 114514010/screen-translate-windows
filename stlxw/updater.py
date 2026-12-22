"""自动更新：启动前问 GitHub releases，有新版就下载、校验、替换，失败可回滚。

契约见 spec: schema/update-api.md
"""

import hashlib
import json
import os
import shutil
import zipfile
import time

SKIP_SECONDS = 7 * 24 * 3600
MAX_PKG = 200 * 1024 * 1024


def ver_tuple(v):
    parts = str(v).lstrip("vV").split(".")
    out = []
    for p in parts[:3]:
        num = ""
        for ch in p:
            if ch.isdigit():
                num += ch
            else:
                break
        out.append(int(num) if num else 0)
    while len(out) < 3:
        out.append(0)
    return tuple(out)


def is_newer(remote, local):
    return ver_tuple(remote) > ver_tuple(local)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pick_asset(release, pattern):
    for a in release.get("assets") or []:
        if a.get("name", "") == pattern:
            return a
    return None


def expect_sha(release, asset):
    """优先取 asset.digest，其次 release body 里的 sha256: <hex>。"""
    d = (asset.get("digest") or "").strip()
    if d.lower().startswith("sha256:"):
        return d.split(":", 1)[1].strip().lower()
    for line in (release.get("body") or "").splitlines():
        s = line.strip().lower()
        if s.startswith("sha256:"):
            return s.split(":", 1)[1].strip()
        if "sha256" in s and "=" in s:
            return s.split("=", 1)[1].strip()
    return None


class UpdateError(Exception):
    pass


class Updater:
    def __init__(self, host, repo, asset, current):
        self.host = host
        self.repo = repo            # owner/name
        self.asset = asset          # 资产名，必须精确匹配
        self.current = current
        self.api = "https://api.github.com/repos/%s/releases/latest" % repo

    # ---- 查询 ----
    def check(self, allow_cached=False):
        cache = self.host.store.get("update_cache") or {}
        now = int(time.time())
        release = None
        if allow_cached and cache.get("at") and now - cache["at"] < 3600 and cache.get("release"):
            release = cache["release"]
        if release is None:
            release = self.host.http.get_json(
                self.api, headers={"Accept": "application/vnd.github+json",
                                   "User-Agent": "stlx-updater"})
            self.host.store.set("update_cache", {"at": now, "release": release})
        tag = release.get("tag_name") or release.get("name") or "0.0.0"
        if not is_newer(tag, self.current):
            return None
        asset = pick_asset(release, self.asset)
        if not asset:
            self.host.audit.log("update_no_asset", ok=False, note=tag)
            return None
        return {"version": str(tag).lstrip("vV"), "url": asset["browser_download_url"],
                "sha256": expect_sha(release, asset), "size": asset.get("size", 0),
                "notes": (release.get("body") or "")[:400]}

    def skipped(self, version):
        s = self.host.store.get("update_skip") or {}
        return s.get("version") == version and int(time.time()) < int(s.get("until", 0))

    def skip(self, version):
        self.host.store.set("update_skip", {"version": version,
                                            "until": int(time.time()) + SKIP_SECONDS})

    # ---- 应用 ----
    def apply(self, rel, workdir):
        """下载→校验→解包到 versions/<ver>→切换 current；保留上一版用于回滚。"""
        os.makedirs(workdir, exist_ok=True)
        pkg = os.path.join(workdir, "download.pkg")
        t0 = time.time()
        self.host.http.download(rel["url"], pkg, max_bytes=MAX_PKG)
        actual = sha256_file(pkg)
        # spec/schema/update-api.md：既无 asset.digest 也无说明里的 sha256 → 拒绝安装
        if not rel.get("sha256"):
            os.unlink(pkg)
            self.host.audit.log("update_no_sha", ok=False, note=rel["version"])
            raise UpdateError("发布缺少 sha256，拒绝安装")
        if actual != rel["sha256"].lower():
            os.unlink(pkg)
            self.host.audit.log("update_sha_mismatch", ok=False, note=rel["version"])
            raise UpdateError("校验和不匹配，已丢弃下载包")
        vdir = os.path.join(workdir, "versions", rel["version"])
        tmp = vdir + ".new"
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        _safe_extract(pkg, tmp)
        os.unlink(pkg)
        if os.path.isdir(vdir):
            shutil.rmtree(vdir)
        os.rename(tmp, vdir)
        prev = self._current_dir(workdir)
        self._write_current(workdir, rel["version"])
        if prev and os.path.basename(prev) != rel["version"]:
            self._write(workdir, "prev.txt", os.path.basename(prev))
        self.host.audit.log("update_applied", ok=True, note=rel["version"],
                            down=int(rel.get("size") or 0), ms=int((time.time() - t0) * 1000))
        return vdir

    def rollback(self, workdir):
        prev = self._read(workdir, "prev.txt")
        if not prev or not os.path.isdir(os.path.join(workdir, "versions", prev)):
            raise UpdateError("没有可回滚的版本")
        self._write_current(workdir, prev)
        self.host.audit.log("update_rollback", ok=True, note=prev)
        return os.path.join(workdir, "versions", prev)

    # ---- 内部 ----
    def _current_dir(self, workdir):
        v = self._read(workdir, "current.txt")
        if not v:
            return None
        d = os.path.join(workdir, "versions", v)
        return d if os.path.isdir(d) else None

    def _write_current(self, workdir, v):
        self._write(workdir, "current.txt", v)

    @staticmethod
    def _read(workdir, name):
        try:
            with open(os.path.join(workdir, name), encoding="utf-8") as f:
                return f.read().strip()
        except OSError:
            return ""

    @staticmethod
    def _write(workdir, name, val):
        p = os.path.join(workdir, name)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(val)
        os.replace(tmp, p)


def _safe_extract(pkg, dest):
    """zip 解包：拒绝绝对路径、..、符号链接，限制条目数与展开后体积。"""
    if not zipfile.is_zipfile(pkg):
        raise UpdateError("包格式不对（不是 zip）")
    total = 0
    with zipfile.ZipFile(pkg) as zf:
        infos = zf.infolist()
        if len(infos) > 5000:
            raise UpdateError("包内文件过多")
        for i in infos:
            name = i.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/"):
                raise UpdateError("包内含越界路径：%s" % name)
            mode = (i.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise UpdateError("包内含符号链接：%s" % name)
            total += i.file_size
            if total > MAX_PKG:
                raise UpdateError("解包后体积超限")
        zf.extractall(dest)
