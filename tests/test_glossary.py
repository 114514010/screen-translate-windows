import json
import os

from stlxw import glossary as G


def _vectors(spec_dir):
    p = os.path.join(spec_dir, "vectors", "glossary.vec.tsv")
    rows = []
    with open(p, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 4:
                continue
            rows.append((parts[0], parts[1], parts[2], parts[3]))
    return rows


def test_parse_format(terms_text, spec_dir):
    terms = G.parse(terms_text)
    with open(os.path.join(spec_dir, "terms", "MANIFEST.json"), encoding="utf-8") as f:
        man = json.load(f)
    # 清单里的 entries 是「非注释行数」，同名重复行会被后者覆盖，所以去重后再比
    uniq = {ln.split("=>")[0].strip().lower() for ln in terms_text.splitlines()
            if ln.strip() and not ln.strip().startswith("#") and "=>" in ln}
    assert len(terms) == len(uniq) <= man["entries"]
    t = {x.en.lower(): x for x in terms}["transformer"]
    assert t.zh == "Transformer"
    assert "变压器" in t.alt
    assert t.guard is not None


def test_guard_blocks_power_context(terms_text):
    terms = G.parse(terms_text)
    assert not G.match("The power transformer failed during the storm.", terms)
    assert G.match("A 12-layer Transformer encoder with 8 heads.", terms)


def test_correct_replaces_alt(terms_text):
    terms = G.parse(terms_text)
    matched = G.match("The attention mechanism matters.", terms)
    out, hit, total = G.correct("注意机制很重要", matched)
    assert "注意力机制" in out
    assert hit == 1 and total == 1


def test_dup_last_wins():
    terms = G.parse("token => 词元\ntoken => 标记 token\n")
    assert len(terms) == 1 and terms[0].zh == "标记 token"


def test_rejects_oversized_lines():
    terms = G.parse("x" * 500 + " => 坏\nok => 好\n")
    assert [t.zh for t in terms] == ["好"]


def test_cross_end_vectors(spec_dir, terms_text):
    terms = G.parse(terms_text)
    for vid, src, must, mustnot in _vectors(spec_dir):
        matched = G.match(src, terms)
        names = {t.en.lower() for t in matched}
        for pair in [p for p in must.split(";") if p.strip()]:
            en = pair.split("=")[0].strip().lower()
            assert en in names, "%s 应命中 %s" % (vid, en)
        for bad in [p for p in mustnot.split(";") if p.strip()]:
            assert bad.strip().lower() not in names, "%s 不应命中 %s" % (vid, bad)
