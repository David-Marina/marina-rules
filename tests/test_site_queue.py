"""The verification queue (scripts/build_site.py, verify/): every record below 'verified' once, in the stated order,
with what it has; the checker rule list follows the checker; CONTRIBUTING's worked example follows the data."""
import contextlib
import html
import importlib.util
import io
import json
import os
import re
from collections import Counter

import pytest
import yaml

import marina_rules as mr
from marina_rules_core import check, markets

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_spec = importlib.util.spec_from_file_location("build_site_queue", os.path.join(ROOT, "scripts", "build_site.py"))
site = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(site)


@pytest.fixture(scope="module")
def built():
    files = {k: v.decode("utf-8") for k, v in site.build().items()}
    return {"text": files, "manifest": json.loads(files["site.json"])}


def _queue_pages(manifest):
    return [p for p in manifest["pages"] if p["kind"] == "queue"]


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
        return fh.read()


def test_checker_rules_are_what_the_checker_looks_up(monkeypatch):
    seen = set()
    answer_for, common_results = markets.answer_for, markets.common_results

    def answer(rule, *a, **k):
        seen.add(rule)
        return answer_for(rule, *a, **k)

    def common(*a, rules, **k):
        seen.update(rules)
        return common_results(*a, rules=rules, **k)

    monkeypatch.setattr(markets, "answer_for", answer)
    monkeypatch.setattr(markets, "common_results", common)
    for name in ("fills_ok.csv", "fills_bad.csv"):
        with contextlib.redirect_stdout(io.StringIO()):
            check.main([os.path.join(ROOT, "examples", name)])
    assert seen == set(site.CHECKER_RULES)


def test_the_checker_reads_fee_rules_for_stocks_only(monkeypatch, tmp_path):
    """So the queue must not say it reads the fee records of funds, REITs and convertible bonds."""
    assert set(site.CHECKER_FEE_RULES) < set(site.CHECKER_RULES)
    seen = set()
    common_results = markets.common_results
    monkeypatch.setattr(markets, "common_results", lambda *a, rules, **k: (seen.update(rules), common_results(*a, rules=rules, **k))[1])
    log = tmp_path / "fills.csv"
    log.write_text("date,code,side,price,qty,prev_close,market,scope,fee,turnover\n"
                   "2024-06-14,113050,buy,110,10,110,XSHG,convertible,1,1100\n"
                   "2024-06-14,510300,sell,3.5,100,3.5,XSHG,etf,1,350\n")
    with contextlib.redirect_stdout(io.StringIO()) as out:
        check.main([str(log)])
    assert json.loads(out.getvalue())["fee_check"]["rows_checked"] == 0
    assert not seen & set(site.CHECKER_FEE_RULES)
    rows = site.queue_rows(mr.records(), site.release_date())
    fee = [r for r in rows if r["key"][3] in site.CHECKER_FEE_RULES and r["key"][0] == "cn"]
    assert {r["key"][2] for r in fee if r["group"] == 1} <= {"stock", "bse_stock"}
    assert any(r["key"][2] == "convertible" and r["group"] > 1 for r in fee)


def test_release_date_is_the_data_version():
    assert site.release_date() == mr.VERSION.replace(".", "-")


def test_every_record_below_verified_is_queued_once(built):
    m = built["manifest"]
    ids = Counter(i for p in _queue_pages(m) for i in p["queue_ids"])
    below = {r.id for r in mr.records() if r.verification != "verified"}
    assert set(ids) == below and set(ids.values()) == {1}
    (index,) = [p for p in m["pages"] if p["kind"] == "queue_index"]
    assert index["records"] == len(below)
    assert m["counts"]["queue_pages"] == len(_queue_pages(m))
    for p in _queue_pages(m):
        assert p["path"] == f"verify/{p['market'].lower().replace('+', '-')}/{p['rule']}.html"
        assert p["md"] in built["text"] and p["path"] in built["text"]


def _group(rs, today):
    """The order's groups, from the sentence on the page."""
    r0 = rs[0]
    if any(r.verification == "unverified" for r in rs):
        return 0
    if r0.file.startswith("cn/") and r0.rule in site.CHECKER_RULES and (
            r0.rule not in site.CHECKER_FEE_RULES or r0.scope in ("stock", "bse_stock")) and set(r0.market.split("+")) <= {"XSHG", "XSHE", "BJSE"}:
        return 1
    if any(r.effective_from <= today and (r.effective_to is None or today < r.effective_to) for r in rs):
        return 2
    return 3


def test_rows_follow_the_stated_order(built):
    today = site.release_date()
    rows = site.queue_rows(mr.records(), today)
    keys = [(g["group"], -g["span"]) for g in rows]
    assert keys == sorted(keys)
    for g in rows:
        assert g["group"] == _group(g["records"], today)
        assert {(r.file.split("/")[0], r.market, r.scope, r.rule) for r in g["records"]} == {g["key"]}
    assert rows[0]["group"] == 0 and any(r.verification == "unverified" for r in rows[0]["records"])
    sentence = site.queue_order_sentence(today)
    assert sentence.count(". ") == 0 and sentence.endswith(".")        # one sentence
    t = built["text"]
    assert site.md_inline(sentence) in t["verify/index.html"] and sentence in t["verify/index.md"]
    # the index lists the rows in this order, ranks 1..n
    ranks = [int(x) for x in re.findall(r"^\| (\d+) \| \[", t["verify/index.md"], re.M)]
    assert ranks == list(range(1, len(rows) + 1))


def test_each_row_shows_values_intervals_sources_and_notes(built):
    t = built["text"]
    by_id = {r.id: r for r in mr.records()}
    for p in _queue_pages(built["manifest"]):
        h, md = t[p["path"]], t[p["md"]]
        for rid in p["queue_ids"]:
            r = by_id[rid]
            assert f"<code>{html.escape(rid)}</code>" in h and f"`{rid}`" in md
            row = next(line for line in md.split("\n") if line.startswith(f"| `{rid}` |"))
            fr, to = site.iv(r.effective_from, r.effective_to)
            assert f"| {fr} | {to} | {r.verification} |" in row
            assert site.cell_md(site.record_value_md(r)) in row
            for s in r.sources:
                assert html.escape(s["url"]) in h and f"<{s['url']}>" in md
                for k in ("publisher", "title"):
                    assert site.cell_md(s[k]) in md
            if r.notes:
                assert " ".join(r.notes.split()) in md
                assert html.escape(" ".join(r.notes.split())) in h


def test_pages_state_what_raises_a_level_and_promise_nothing(built):
    t = built["text"]
    readme = dict(site.verification_levels(_read("README.md")))
    for k in [p["path"] for p in _queue_pages(built["manifest"])] + ["verify/index.html"]:
        page = t[k]
        assert site.md_inline(readme["verified"]) in page and site.md_inline(readme["single-source"]) in page
        assert "content_sha256" in page
        words = html.unescape(re.sub(r"<[^>]+>", " ", page))
        assert not re.search(r"\b(within \d+|will be (reviewed|merged|answered)|reply|respond)\b", words, re.I), k
        assert "which document is missing" in words


def test_queue_is_linked_from_the_index_llms_and_contributing(built):
    t = built["text"]
    assert 'href="verify/index.html"' in t["index.html"]
    assert "](verify/index.md)" in t["llms.txt"]
    contributing = _read("CONTRIBUTING.md")
    assert contributing.count("https://david-marina.github.io/marina-rules/verify/index.html") == 1


# --- CONTRIBUTING.md "Verify an existing record" -------------------------------------------------------------------
def _section():
    text = _read("CONTRIBUTING.md")
    assert text.count("\n## Verify an existing record\n") == 1
    return text.split("\n## Verify an existing record\n", 1)[1].split("\n## ", 1)[0]


def test_the_worked_example_is_a_record_of_the_data():
    sec = _section()
    rid = re.search(r"Example, `([^`]+)`", sec).group(1)
    r = {x.id: x for x in mr.records()}[rid]
    assert f"value `{r.value}` from `{r.effective_from}`" in sec
    assert r.effective_to is None and "open-ended" in sec
    assert f"`{r.verification}`" in sec and r.verification != "verified"     # it is in the queue
    html_src, pdf_src = [s for s in r.sources if s["hash_kind"] == "text"], [s for s in r.sources if s["hash_kind"] == "bytes"]
    (h,), (pdf,) = html_src, pdf_src
    assert f"`{h['url']}`" in sec and f"`content_sha256: {h['content_sha256']}`" in sec
    quoted = re.search(r"quoting `([^`]+)`", sec).group(1)
    assert quoted in h["quote"]
    cmd = re.search(r"```bash\n(.+?)\n```", sec, re.S).group(1)
    assert cmd == f'python scripts/hash_source.py {h["url"]} --quote "{quoted}"'
    assert f"`content_sha256: {pdf['content_sha256']}`" in sec
    value_words = re.search(r"includes `([^`]+)`", sec).group(1)
    assert value_words in pdf["quote"] and value_words.endswith("重新上市首日") and r.scope == "relisted_day1_main"
    note = re.search(r'notes say why it is `single-source`: "([^"]+)"', sec).group(1)
    assert note in " ".join(r.notes.split())


def test_the_steps_name_the_script_and_each_outcome():
    sec = _section()
    for words in ("scripts/hash_source.py", "--quote", "--file", "**It agrees**", "**It disagrees**",
                  "**It cannot be found**"):
        assert words in sec, words
    assert not re.search(r"\bwithin \d+|\b\d+ (hours|days|weeks)\b", sec)


def test_the_issue_forms_named_in_contributing_exist():
    sec = _section()
    names = {}
    d = os.path.join(ROOT, ".github", "ISSUE_TEMPLATE")
    for fn in os.listdir(d):
        if fn.endswith(".yml") and fn != "config.yml":
            with open(os.path.join(d, fn), encoding="utf-8") as fh:
                names[yaml.safe_load(fh)["name"]] = fn
    for name in re.findall(r"issue form \*([^*]+)\*|; \*([^*]+)\* takes", sec):
        assert next(n for n in name if n) in names
    form = os.path.join(d, names["A record checked against its source"])
    with open(form, encoding="utf-8") as fh:
        f = yaml.safe_load(fh)
    assert set(f) <= {"name", "description", "title", "labels", "assignees", "body"}
    required = {b["id"] for b in f["body"] if b["type"] != "markdown" and (b.get("validations") or {}).get("required")}
    assert {"record", "source", "result", "hash", "quote", "citation"} <= required
    ids = [b["id"] for b in f["body"] if b["type"] != "markdown"]
    assert len(ids) == len(set(ids))
    assert "A rule is wrong" in names
