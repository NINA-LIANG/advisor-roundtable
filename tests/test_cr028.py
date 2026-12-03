"""CR-028：全站重新排版（導覽列四個下拉選單、首頁第一屏、頁首一致）"""
import re

import build_site

WEB = build_site.ROOT / "web"


def nav_of(html):
    return html[html.index('<nav class="sitenav"'):html.index("</nav>", html.index('<nav class="sitenav"'))]


def test_nav_has_four_menus_from_drawer():
    html = (WEB / "market.html").read_text(encoding="utf-8")
    nav = nav_of(html)
    assert re.findall(r"<summary>([^<]+)</summary>", nav) == ["學習", "查資料", "練習", "關於"]
    # 選單裡的頁面和左側目錄是同一份
    drawer_rels = [rel for _, _, items in build_site.DRAWER for rel, _, _ in items]
    assert nav.count("<a ") - 1 == len(drawer_rels)          # 減掉站名
    assert "data-here" in nav.split("<summary>查資料")[0].rsplit("<details", 1)[1]   # 目前這頁所在的選單有標示


def test_every_page_gets_same_nav_and_width():
    for name in ("index.html", "sim.html", "news.html", "desk.html", "about.html", "exam.html"):
        html = (WEB / name).read_text(encoding="utf-8")
        assert 'class="navin"' in html and html.count('class="dd"') + html.count('class="dd" data-here') >= 4, name
    css = (WEB / "_shared.css").read_text(encoding="utf-8")
    assert ".wrap{max-width:1120px}" in css and "position:sticky" in css


def test_homepage_puts_search_first():
    src = (WEB / "index.template.html").read_text(encoding="utf-8")
    hero = src[src.index('<header class="hero">'):src.index("</header>")]
    assert 'class="what"' not in hero and hero.count("<p") == 1          # 標題下只剩一行說明
    jump = src[src.index('<nav class="jump"'):src.index("</nav>", src.index('<nav class="jump"'))]
    for target in re.findall(r'href="#([\w-]+)"', jump):
        assert f'id="{target}"' in src, target                             # 每個跳轉按鈕都有對應區塊
    assert src.index('<nav class="jump"') < src.index('id="stock"')


def test_titles_are_consistent():
    for name in ("lab", "sim", "rates", "dividend", "learn", "market"):
        src = (WEB / f"{name}.template.html").read_text(encoding="utf-8")
        assert "姊妹頁</div>" not in src, name
        h1 = re.search(r"<h1>([^<]+)</h1>", src).group(1)
        assert not re.match(r"[\U0001F300-\U0001FAFF]", h1), (name, h1)  # 表情符號放在標題後面
