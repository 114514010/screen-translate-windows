import io
import os
import zipfile

import pytest

from stlxw import updater as U
from stlxw.host import Host


def test_semver():
    assert U.ver_tuple("v0.1.2") == (0, 1, 2)
    assert U.ver_tuple("1.0") == (1, 0, 0)
    assert U.is_newer("0.1.1", "0.1.0")
    assert not U.is_newer("0.1.0", "0.1.0")


def _zip(path, files):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def test_extract_rejects_traversal(tmp_path):
    p = tmp_path / "bad.zip"
    _zip(str(p), {"../evil.txt": "x"})
    with pytest.raises(U.UpdateError):
        U._safe_extract(str(p), str(tmp_path / "out"))


def test_extract_ok(tmp_path):
    p = tmp_path / "ok.zip"
    _zip(str(p), {"stlxw/x.txt": "hello", "run.bat": "@echo off"})
    dest = tmp_path / "out"
    U._safe_extract(str(p), str(dest))
    assert (dest / "stlxw" / "x.txt").read_text() == "hello"
    assert (dest / "run.bat").read_text().startswith("@echo")


def test_extract_rejects_non_zip(tmp_path):
    p = tmp_path / "x.zip"
    p.write_bytes(b"not a zip")
    with pytest.raises(U.UpdateError):
        U._safe_extract(str(p), str(tmp_path / "out"))


class FakeHttp:
    def __init__(self, payload=b"pkg", release=None):
        self.payload = payload
        self.release = release or {}

    def get_json(self, url, headers=None, timeout=8):
        return self.release

    def download(self, url, dest, max_bytes=0, timeout=60):
        with open(dest, "wb") as f:
            f.write(self.payload)
        return len(self.payload)


def _host(tmp_path, http):
    h = Host(config_dir=str(tmp_path / "cfg"))
    h.http = http
    return h


def test_check_and_apply_and_rollback(tmp_path):
    pkg = tmp_path / "pkg.zip"
    _zip(str(pkg), {"stlxw/new.txt": "new"})
    data = pkg.read_bytes()
    digest = U.sha256_file(str(pkg))
    rel = {"tag_name": "v0.2.0", "body": "sha256: " + digest,
           "assets": [{"name": "stlx-windows-x64.zip",
                       "browser_download_url": "https://github.com/x",
                       "size": len(data)}]}
    h = _host(tmp_path, FakeHttp(payload=data, release=rel))
    up = U.Updater(h, "o/r", "stlx-windows-x64.zip", "0.1.0")
    got = up.check()
    assert got["version"] == "0.2.0" and got["sha256"] == digest
    work = str(tmp_path / "work")
    path = up.apply(got, work)
    assert os.path.isfile(os.path.join(path, "stlxw", "new.txt"))
    assert open(os.path.join(work, "current.txt")).read() == "0.2.0"
    rel2 = {"tag_name": "v0.3.0", "body": "sha256: " + digest,
            "assets": [dict(rel["assets"][0])]}
    h.http = FakeHttp(payload=data, release=rel2)
    up2 = U.Updater(h, "o/r", "stlx-windows-x64.zip", "0.1.0")
    up2.apply(up2.check(), work)
    assert open(os.path.join(work, "current.txt")).read() == "0.3.0"
    assert up2.rollback(work).endswith("0.2.0")
    assert open(os.path.join(work, "current.txt")).read() == "0.2.0"


def test_apply_rejects_bad_sha(tmp_path):
    pkg = tmp_path / "pkg.zip"
    _zip(str(pkg), {"stlxw/a.txt": "a"})
    data = pkg.read_bytes()
    h = _host(tmp_path, FakeHttp(payload=data))
    up = U.Updater(h, "o/r", "stlx-windows-x64.zip", "0.1.0")
    with pytest.raises(U.UpdateError):
        up.apply({"version": "0.2.0", "url": "https://github.com/x",
                  "sha256": "deadbeef", "size": len(data)}, str(tmp_path / "work"))


def test_skip_window(tmp_path):
    up = U.Updater(_host(tmp_path, FakeHttp()), "o/r", "x", "0.1.0")
    assert not up.skipped("0.2.0")
    up.skip("0.2.0")
    assert up.skipped("0.2.0") and not up.skipped("0.3.0")


def test_download_rejects_non_github(tmp_path):
    from stlxw.host import Http, PluginError
    with pytest.raises(PluginError):
        Http().download("http://evil.example.com/a.zip", str(tmp_path / "x"))  # allow-check


def test_apply_rejects_missing_sha(tmp_path):
    """spec 要求 fail-closed：发布里没有 sha256 时一行都不能落地。"""
    pkg = tmp_path / "pkg.zip"
    _zip(str(pkg), {"stlxw/a.txt": "a"})
    data = pkg.read_bytes()
    h = _host(tmp_path, FakeHttp(payload=data))
    up = U.Updater(h, "o/r", "stlx-windows-x64.zip", "0.1.0")
    work = tmp_path / "work"
    with pytest.raises(U.UpdateError):
        up.apply({"version": "0.2.0", "url": "https://github.com/x", "size": len(data)}, str(work))
    assert not (work / "versions").exists()
    assert not (work / "current.txt").exists()
