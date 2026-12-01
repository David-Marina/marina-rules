"""The weekly source watch follows a column document by document where the listing page has no links (BSE)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import source_watch as sw  # noqa: E402

NAME = "BSE trading management"
CONF = sw.CHAINS[NAME]


def _page(title: str, date: str, newer: str | None, older: str | None) -> bytes:
    """The parts of a BSE document page the watch reads, as the site writes them (2026-12-01)."""
    prev = (f'<a  href="{newer}" class="hrefaddviews" infoid="1">\n\t<div class="InfoPrev"></div>\n</a>' if newer else
            '<a href="javascript:void(0);" style="cursor:default;">\n\t<div class="InfoPrev disabled"></div>\n</a>')
    nxt = f'<a  href="{older}" class="hrefaddviews" infoid="2">\n\t<div class="InfoNext"></div>\n</a>' if older else ""
    body = (f"<html><head><title>{title} </title></head><body>" + "x" * 600 + f'<span class="date_span">{date}</span>'
            f'<div class="in_bottom clearfix">{prev}<a  href="/business/jygl_list.html" class="hrefaddviews">'
            f'<div class="InfoList"></div></a>{nxt}</div></body></html>')
    return body.encode("utf-8")


SITE = {
    "https://www.bse.cn/jygl_list/1.html": _page("旧通知", "2026-11-22", "/jygl_list/2.html", None),
    "https://www.bse.cn/jygl_list/2.html": _page("关于修订交易规则的公告", "2026-12-02", "/jygl_list/3.html", "/jygl_list/1.html"),
    "https://www.bse.cn/jygl_list/3.html": _page("另一份通知", "2026-12-03", None, "/jygl_list/2.html"),
}


def test_nothing_newer_reports_nothing_and_keeps_the_head():
    head = "https://www.bse.cn/jygl_list/3.html"
    assert sw.follow_chain(NAME, CONF, head, SITE.get) == ([], head, None)


def test_every_newer_document_is_reported_whatever_its_title():
    found, head, failed = sw.follow_chain(NAME, CONF, "https://www.bse.cn/jygl_list/1.html", SITE.get)
    assert failed is None and head == "https://www.bse.cn/jygl_list/3.html"
    assert [(f["url"][-6:], f["date"], f["title"], f["listing"]) for f in found] == [
        ("2.html", "2026-12-02", "关于修订交易规则的公告", NAME), ("3.html", "2026-12-03", "另一份通知", NAME)]
    assert not any(k in found[1]["title"] for k in sw.KEYWORDS) and found[1]["keywords"] == ["new document"]
    rep = {"date": "2026-12-07", "listings_checked": 7, "drift": [], "unreachable": [], "new_items": found}
    md = sw.to_markdown(rep)
    assert "另一份通知" in md and "Nothing needs a human" not in md


def test_a_page_that_cannot_be_read_is_reported_and_the_head_does_not_pass_it():
    site = dict(SITE); site["https://www.bse.cn/jygl_list/3.html"] = b""
    found, head, failed = sw.follow_chain(NAME, CONF, "https://www.bse.cn/jygl_list/1.html", lambda u: site.get(u, b""))
    assert [f["url"][-6:] for f in found] == ["2.html"] and head.endswith("/2.html") and failed.endswith("/3.html")
    assert sw.follow_chain(NAME, CONF, "https://www.bse.cn/jygl_list/9.html", lambda u: b"") == (
        [], "https://www.bse.cn/jygl_list/9.html", "https://www.bse.cn/jygl_list/9.html")


def test_the_link_to_the_older_document_is_never_followed():
    seen = []
    def get(u):
        seen.append(u); return SITE[u]
    sw.follow_chain(NAME, CONF, "https://www.bse.cn/jygl_list/2.html", get)
    assert seen == ["https://www.bse.cn/jygl_list/2.html", "https://www.bse.cn/jygl_list/3.html"]
