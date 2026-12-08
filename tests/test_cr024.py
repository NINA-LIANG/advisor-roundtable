"""CR-024：我的投資紀律（瀏覽器內計算）"""
import json
import re

import build_site


def test_discipline_page_is_local_only():
    html = build_site.new_pages(build_site.status())["discipline.html"]
    assert "/*PX*/" not in html and 'localStorage.setItem("discipline"' in html
    assert "fetch(" not in html and "XMLHttpRequest" not in html and "sendBeacon" not in html   # 不上傳
    assert 'KYC_BLOCK="保守型"' in html and "help.html#debt" in html


def test_discipline_prices_come_from_universe():
    px = json.loads(build_site.discipline_px())
    uni = json.loads((build_site.ROOT / "data" / "universe.json").read_text(encoding="utf-8"))
    assert px["asof"] == uni["asof"]
    assert px["s"]["2330"][3] == "s" and px["s"]["0050"][3] == "e"
    assert all(v[1] > 0 for v in px["s"].values())


def test_discipline_in_nav():
    # CR-037：和百萬模擬倉併成「自己練習」一組，從模擬倉頁首的分頁列進入
    assert build_site.TAB_OF["discipline.html"][0] == "自己練習" and "discipline.html" in build_site.META
    assert re.search(r"discipline\.html", build_site.PAGE_URL["discipline.html"])
