"""CR-038 大頁面變輕：台股全覽、除權息、理專辦公室的大份資料改成打開頁面後讀 web/data/ 的 JSON"""
import json
from pathlib import Path

import build_site

ROOT = Path(build_site.ROOT)
WEB = ROOT / "web"


def test_big_pages_no_longer_embed_data():
    for page, items in build_site.DEFERRED.items():
        html = (WEB / page).read_text(encoding="utf-8")
        assert len(html.encode()) < 200_000, page                     # 原本 1.37 MB／278 KB／568 KB
        assert html.count("data-deferred") == 2, page                 # 讀資料的小程式 + 等資料的主程式
        for ph, f in items:
            assert ph not in html and f'__D["{f}"]' in html, (page, f)


def test_page_data_matches_source_files():
    for f, make in build_site.PAGE_DATA.items():
        d = json.loads(make())
        src = ROOT / "data" / f
        if src.exists():
            assert d == json.loads(src.read_text(encoding="utf-8")), f
    assert set(json.loads(build_site.PAGE_DATA["memory.json"]())) == {p.stem for p in (ROOT / "data" / "memory").glob("*.json") if p.stem != "index"}


def test_every_deferred_file_is_published():
    need = {f for items in build_site.DEFERRED.values() for _, f in items}
    assert need <= set(build_site.PAGE_DATA)


def test_bare_mode_still_inlines():
    build_site.INLINE_DATA = True
    try:
        html = build_site.deferred("<script>\nconst U=/*UNIVERSE*/, HD=/*HOLDINGS*/, FIN=/*FIN*/;\n</script>", "market.html")
    finally:
        build_site.INLINE_DATA = False
    assert "data-deferred" not in html and '"asof"' in html
