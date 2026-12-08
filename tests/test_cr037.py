"""CR-037 第二輪整合：導覽再併四組（19→13）、首頁學習內容搬到理專內行筆記、變更紀錄合併後自動改已核准"""
import json
from pathlib import Path

import build_site

ROOT = Path(build_site.ROOT)
WEB = ROOT / "web"


def test_new_groups():
    groups = {name: [rel for rel, *_ in items] for name, items in build_site.TABS}
    assert groups["關於本站"] == ["about.html", "charter.html", "corrections.html"]
    assert groups["研究與文件"] == ["academy.html", "kb.html"]
    assert groups["求助與意見"] == ["help.html", "feedback.html"]
    assert groups["自己練習"] == ["sim.html", "discipline.html"]
    assert groups["投資教室"] == ["class.html", "learn.html", "insider.html", "mood.html"]


def test_every_page_still_reachable_from_nav_or_tabbar():
    """併組不能讓任何一頁變成沒有入口"""
    nav = {rel for _, _, items in build_site.DRAWER for rel, *_ in items}
    tabs = {rel for _, items in build_site.TABS for rel, *_ in items}
    listed = set(build_site.META) - set(build_site.UNLISTED)
    assert listed <= nav | tabs, listed - nav - tabs


def test_insider_page_has_moved_content():
    html = (WEB / "insider.html").read_text(encoding="utf-8")
    for key in ('id="insTabs"', 'id="site-gloss"', 'id="lib"', "const SRC={", "法規底線"):
        assert key in html, key
    assert "og/insider.jpg" in html


def test_homepage_keeps_quiz_and_links_to_insider():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'id="quiz"' in html and 'href="insider.html"' in html
    for gone in ('id="insTabs"', 'id="lib"', 'id="site-gloss"', 'id="insCal"'):
        assert gone not in html, gone
    # 首頁只帶小測驗的資料
    tpl = (WEB / "index.template.html").read_text(encoding="utf-8")
    assert "INS.sections" not in tpl and "INS.calendar" not in tpl
    ins = json.loads((ROOT / "knowledge" / "insider.zh.json").read_text(encoding="utf-8"))
    assert ins["quiz"]["title"] in html


def test_cr_approve_only_touches_pending_rows_named_in_pr():
    import cr_approve
    text = ("| 編號 | 提出日期 | 提出者 | 變更內容 | 憲章依據 | 等級 | 決定者與決定 | 狀態 | PR |\n|---|---|---|---|---|---|---|---|---|\n"
            "| CR-090 | 2026-12-08 | 梁瑜庭（需求者） | 甲 | 無 | 外層調整 | 梁瑜庭；選定 | 待核准 |  |\n"
            "| CR-091 | 2026-12-08 | 梁瑜庭（需求者） | 乙 | 無 | 外層調整 | 梁瑜庭；選定；2026-12-07 合併 #80 核准 | 已核准 | #80 |\n"
            "| CR-092 | 2026-12-08 | 梁瑜庭（需求者） | 丙 | 無 | 外層調整 | 梁瑜庭；選定 | 待核准 | #81 |")
    out, changed = cr_approve.approve(text, {"CR-090", "CR-091"}, "99", "2026-12-08")
    assert changed == ["CR-090"]
    rows = out.split("\n")
    assert rows[2] == "| CR-090 | 2026-12-08 | 梁瑜庭（需求者） | 甲 | 無 | 外層調整 | 梁瑜庭；選定；2026-12-08 合併 #99 核准 | 已核准 | #99 |"
    assert rows[3:] == text.split("\n")[3:]          # 已核准的、沒提到的都不動


def test_cr_approve_keeps_real_log_parseable():
    import build_catalog
    import cr_approve
    text = (ROOT / "docs" / "變更紀錄.md").read_text(encoding="utf-8")
    pending = [r["編號"] for r in build_catalog.md_tables(text)[0] if r["狀態"] == "待核准"]
    out, changed = cr_approve.approve(text, set(pending), "999", "2026-12-08")
    assert changed == pending
    rows = build_catalog.md_tables(out)[0]
    assert all(r["狀態"] == "已核准" and r["PR"] == "#999" for r in rows if r["編號"] in pending)
