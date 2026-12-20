import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _find_spec():
    """从 cwd 和本文件向上找 spec 目录（CI 里 checkout 到 spec/ 或同级仓库）。"""
    cands = []
    for base in (os.getcwd(), ROOT):
        d = base
        for _ in range(5):
            cands.append(os.path.join(d, "spec"))
            cands.append(os.path.join(d, "screen-translate-spec"))
            d = os.path.dirname(d)
    env = os.environ.get("SPEC_DIR")
    if env:
        cands.insert(0, env)
    for c in cands:
        if os.path.isfile(os.path.join(c, "vectors", "glossary.vec.tsv")):
            return c
    return None


@pytest.fixture(scope="session")
def spec_dir():
    d = _find_spec()
    if not d:
        pytest.skip("未找到 spec 目录（设置 SPEC_DIR 或同级 checkout）")
    return d


@pytest.fixture()
def terms_text(spec_dir):
    with open(os.path.join(spec_dir, "terms", "terms.txt"), encoding="utf-8") as f:
        return f.read()
