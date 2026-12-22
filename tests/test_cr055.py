"""CR-055 理專辦公室的分頁按鈕：點擊事件要綁在辦公室自己的按鈕列，不是頁首的網站分頁列（CR-035）"""
import re
from pathlib import Path

import build_site

WEB = Path(build_site.ROOT) / "web"
TEMPLATE = (WEB / "desk.template.html").read_text(encoding="utf-8")


def test_desk_tab_click_binds_to_its_own_tablist():
    sel = re.search(r'querySelector\((["\'])(\.tabs.*?)\1\)\.addEventListener\("click"', TEMPLATE)
    assert sel, "找不到分頁按鈕列的點擊事件"
    assert "role=tablist" in sel.group(2).replace('"', ""), f"{sel.group(2)} 會先找到頁首的網站分頁列"
    assert TEMPLATE.count('<div class="tabs" role="tablist">') == 1
    assert 'role="tablist"' not in build_site.tabbar("desk.html")


def test_no_page_with_tabbar_uses_bare_tabs_selector():
    # 頁首分頁列也有 class="tabs"，而且排在頁面內容前面；單獨用 .tabs 一定會選到它
    for _, items in build_site.TABS:
        for rel, *_ in items:
            t = WEB / rel.replace(".html", ".template.html")
            if t.exists():
                assert not re.search(r'querySelector\((["\'])\.tabs\1\)', t.read_text(encoding="utf-8")), rel
