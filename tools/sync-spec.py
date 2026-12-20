"""构建期从 spec 仓同步术语表，并校验 sha256。

契约仓是唯一权威源；本端仓库不存词表（避免两处不一致）。
"""

import hashlib
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEST = os.path.join(ROOT, "stlxw", "data", "terms.txt")


def find_spec():
    env = os.environ.get("SPEC_DIR")
    cands = [env] if env else []
    for base in (os.getcwd(), ROOT):
        d = base
        for _ in range(5):
            cands += [os.path.join(d, "spec"), os.path.join(d, "screen-translate-spec")]
            d = os.path.dirname(d)
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "terms", "MANIFEST.json")):
            return c
    return None


def main():
    spec = find_spec()
    if not spec:
        print("找不到 spec 仓：设 SPEC_DIR，或把它 checkout 到 spec/", file=sys.stderr)
        return 2
    man_path = os.path.join(spec, "terms", "MANIFEST.json")
    src = os.path.join(spec, "terms", "terms.txt")
    with open(man_path, encoding="utf-8") as f:
        man = json.load(f)
    with open(src, "rb") as f:
        data = f.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != man["sha256"]:
        print("词表校验和不一致：%s != %s" % (digest, man["sha256"]), file=sys.stderr)
        return 3
    os.makedirs(os.path.dirname(DEST), exist_ok=True)
    tmp = DEST + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, DEST)
    print("同步 %d 行 / sha256 %s" % (man.get("raw_lines", 0), digest[:16]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
