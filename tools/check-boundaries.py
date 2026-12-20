"""仓库自检：三铁律 + 审计里可自动判定的项。

用法：python3 tools/check-boundaries.py [spec_dir]
"""

import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAD_PATTERNS = [
    (re.compile(r"\bpickle\b"), "禁止 pickle（反序列化 RCE）"),
    (re.compile(r"\byaml\.load\("), "禁止 yaml.load"),
    (re.compile(r"os\.system\("), "禁止 os.system"),
    (re.compile(r"shell\s*=\s*True"), "禁止 shell=True"),
    (re.compile(r"http://(?!127\.0\.0\.1|localhost)[a-z0-9.-]+"), "禁止明文公网地址"),
    (re.compile(r"0\.0\.0\.0"), "服务不得绑 0.0.0.0"),
]
SKIP_DIRS = {".git", "__pycache__", "build", "dist", ".pytest_cache", ".cfg"}
SELF = os.path.abspath(__file__)
ALLOW = "# allow-check"


def py_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            path = os.path.join(base, f)
            if f.endswith(".py") and os.path.abspath(path) != SELF:
                yield path


def check_patterns(errors):
    for path in py_files():
        rel = os.path.relpath(path, ROOT)
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if ALLOW in line:
                    continue
                for rx, msg in BAD_PATTERNS:
                    if rx.search(line):
                        errors.append("%s:%d %s → %s" % (rel, n, msg, line.strip()[:60]))


def check_terms(errors, spec):
    if not spec:
        errors.append("找不到 spec 仓，无法校验术语表")
        return
    man_path = os.path.join(spec, "terms", "MANIFEST.json")
    src = os.path.join(spec, "terms", "terms.txt")
    local = os.path.join(ROOT, "stlxw", "data", "terms.txt")
    with open(man_path, encoding="utf-8") as f:
        man = json.load(f)
    with open(src, "rb") as f:
        want = hashlib.sha256(f.read()).hexdigest()
    if want != man["sha256"]:
        errors.append("spec 里词表与清单不一致")
    if os.path.exists(local):
        with open(local, "rb") as f:
            got = hashlib.sha256(f.read()).hexdigest()
        if got != want:
            errors.append("stlxw/data/terms.txt 与 spec 不一致，先跑 tools/sync-spec.py")
    else:
        errors.append("stlxw/data/terms.txt 缺失，先跑 tools/sync-spec.py")


def check_boundary(errors):
    """端即仓：不许引用别的端。"""
    banned = ("screen_translate_android", "screentranslate", "winui", "wpf", "ML Kit")
    for path in py_files():
        with open(path, encoding="utf-8") as f:
            txt = f.read()
        for b in banned:
            if b in txt:
                errors.append("%s 引用了别的端：%s" % (os.path.relpath(path, ROOT), b))


def check_docs(errors):
    for need in ("README.md", "SECURITY.md", "LICENSE", "VERSION"):
        if not os.path.isfile(os.path.join(ROOT, need)):
            errors.append("缺文件 %s" % need)


def main():
    spec = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SPEC_DIR")
    errors = []
    check_patterns(errors)
    check_terms(errors, spec)
    check_boundary(errors)
    check_docs(errors)
    if errors:
        print("自检未通过：")
        for e in errors:
            print("  -", e)
        return 1
    print("自检通过：代码规范 / 术语一致 / 端边界 / 文档齐全")
    return 0


if __name__ == "__main__":
    sys.exit(main())
