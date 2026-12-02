"""CR-020：每檔股票／ETF 一頁、每日存檔頁"""
import json

import archive_days
import build_site
import site_pages

ROOT = build_site.ROOT


def _sub():
    build_site.pages()
    return site_pages.build_all(build_site.CTX["adv"])


def test_every_stock_and_etf_has_a_page_without_advisor_opinions():
    uni = json.loads((ROOT / "data" / "universe.json").read_text(encoding="utf-8"))
    sub = _sub()
    for r in uni["stock"] + uni["etf"]:
        title, desc, cur, asof, body = sub[f"s/{r[0]}.html"]
        assert r[1] in title and r[0] in desc and asof == uni["asof"]
        # 憲章第四條：個股頁只放公開資料，不放理專看法，保守型的遮蔽才不會被繞過
        for w in ("很看好", "有點看好", "不看好", "不好不壞"):
            assert w not in body, (r[0], w)
        assert "不是</b>買賣建議" in body
    assert "s/index.html" in sub


def test_day_pages_hide_stock_lines_for_conservative_kyc():
    sub = _sub()
    days = sorted(p.stem for p in (ROOT / "data" / "archive").glob("????-??-??.json"))
    assert days, "還沒有存檔"
    for d in days:
        body = sub[f"day/{d}.html"][4]
        assert 'const KYC_BLOCK="保守型"' in body and "data-c=" in body
    idx = (ROOT / "web" / "index.template.html").read_text(encoding="utf-8")
    assert 'const KYC_BLOCK="保守型"' in idx


def test_archive_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setattr(archive_days, "DIR", tmp_path)
    archive_days.main()
    f = sorted(tmp_path.glob("*.json"))[0]
    f.write_text('{"asof":"x"}', encoding="utf-8")
    archive_days.main()
    assert f.read_text(encoding="utf-8") == '{"asof":"x"}'


def test_feed_links_to_day_pages():
    assert f"{build_site.SITE_URL}day/" in build_site.feed()
