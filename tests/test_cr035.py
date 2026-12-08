"""CR-035 合併重複頁面：五組頁面在導覽只留一個入口，頁首用分頁列切換；每頁網址不變"""
import re
from pathlib import Path

import build_site

WEB = Path(build_site.ROOT) / "web"


def nav_rels():
    return [rel for _, _, items in build_site.DRAWER for rel, _, _ in items]


def test_nav_has_13_entries_and_each_group_once():
    rels = nav_rels()
    assert len(rels) == 13 and len(set(rels)) == 13   # CR-037 再併四組：19→13
    for name, items in build_site.TABS:
        members = [rel for rel, *_ in items]
        assert members[0] in rels, name                      # 第一頁是導覽入口
        assert not set(members[1:]) & set(rels), name        # 其餘只出現在分頁列
        for rel in members:
            assert rel in build_site.META and rel in build_site.PAGE_URL, rel


def test_every_tab_page_shows_tabbar_and_marks_itself():
    for name, items in build_site.TABS:
        for rel, *_ in items:
            html = (WEB / rel).read_text(encoding="utf-8")
            bar = html[html.index('<nav class="tabbar"'):html.index("</nav>", html.index('<nav class="tabbar"'))]
            assert bar.count("<a ") == len(items), rel
            cur = re.findall(r'<a [^>]*aria-current="page"[^>]*>.*?</a>', bar)
            assert len(cur) == 1 and f'href="{rel}"' in cur[0], rel
            # 導覽列上，這一組的入口標示為目前所在
            nav = html[html.index('<nav class="sitenav"'):html.index("</nav>", html.index('<nav class="sitenav"'))]
            assert f'href="{items[0][0]}" aria-current="page"' in nav, rel


def test_pages_outside_groups_have_no_tabbar():
    for rel in ("index.html", "market.html", "rates.html", "news.html"):
        assert 'class="tabbar"' not in (WEB / rel).read_text(encoding="utf-8"), rel
