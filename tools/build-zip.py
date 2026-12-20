"""打包：dist/stlx-windows-x64.zip（资产名固定，见 spec/schema/update-api.md）。"""

import hashlib
import os
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "stlx-windows-x64.zip"


def version():
    sys.path.insert(0, ROOT)
    import stlxw
    return stlxw.__version__


def main():
    ver = version()
    out = os.path.join(ROOT, "dist")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, NAME)
    extra = [f for f in ("README.md", "SECURITY.md", "LICENSE", "run.bat")
             if os.path.isfile(os.path.join(ROOT, f))]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, dirs, files in os.walk(os.path.join(ROOT, "stlxw")):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                if not f.endswith((".py", ".txt")):
                    continue
                full = os.path.join(base, f)
                zf.write(full, os.path.relpath(full, ROOT))
        for f in extra:
            zf.write(os.path.join(ROOT, f), f)
    data = open(path, "rb").read()
    print("版本 %s" % ver)
    print("产物 %s  %d 字节" % (path, len(data)))
    print("sha256: %s" % hashlib.sha256(data).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
