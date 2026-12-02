"""CR-023：每頁分享卡、英文版、人氣小報自動出刊"""
import json

import pytest

import build_site
import fetch_popular as fp

ROOT = build_site.ROOT
RAW = json.loads((ROOT / "tests" / "golden" / "twse_etfrank_202610.json").read_text(encoding="utf-8"))
UNI = {"etf": [["00981A", "主動統一台股增長", "上市", "主動式", 1, 0, 0], ["00999", "測試台灣50", "上市", "指數／主題", 1, 0, 0],
               ["00998", "測試半導體", "上市", "指數／主題", 1, 0, 0], ["00997", "測試正2", "上市", "槓桿反向", 1, 0, 0]],
       "stock": [["2330", "台積電", "上市", "半導體業", 1, 0, 0, 1994, 1], ["2603", "長榮", "上市", "航運業", 1, 0, 0, 1987, 1]]}
OLD = {"issue": "2026-10-22", "dca_month": "2026-09", "dca_etf": [["0050", "元大台灣50", 1275993, "市值型"]],
       "dca_stock": [["2884", "玉山金", 26214, "金融"]], "holders": [], "market": {"month": "2026-09"},
       "sources": [["證交所 定期定額交易戶數統計排行月報表", "https://www.twse.com.tw/zh/products/broker/month-rank.html"], ["其他", "https://example.org"]]}


def test_popular_builds_new_month_and_keeps_manual_parts():
    new = fp.build(RAW, OLD, UNI, "2026-12-02")
    assert new["dca_month"] == "2026-10" and new["issue"] == "2026-12-02"
    assert new["dca_etf"][0] == ["0050", "元大台灣50", 1309883, "市值型"]        # 沿用上一期分類
    assert new["dca_stock"][0] == ["2330", "台積電", 241218, "半導體"]          # 依上市櫃清單判斷
    assert len(new["dca_etf"]) == len(new["dca_stock"]) == 20
    assert new["holders"] == [] and new["market"] == {"month": "2026-09"}      # 人工整理的部分不動
    assert new["dca_prev"]["month"] == "2026-09" and new["dca_prev"]["etf"]["0050"] == 1275993
    assert [s[1] for s in new["sources"]].count(fp.SRC[1]) == 1


def test_popular_same_month_is_not_rewritten_and_bad_reply_raises():
    new = fp.build(RAW, OLD, UNI, "2026-12-02")
    assert fp.build(RAW, new, UNI, "2026-12-03") is None
    with pytest.raises(ValueError):
        fp.build({"stat": "很抱歉，沒有符合條件的資料!"}, OLD, UNI, "2026-12-02")
    with pytest.raises(ValueError):
        fp.build({**RAW, "data": RAW["data"][:3]}, OLD, UNI, "2026-12-02")


def test_popular_type_rules():
    assert fp.etf_type("00999", "測試台灣50", {}, {"00999": "指數／主題"}) == "市值型"
    assert fp.etf_type("00998", "測試半導體", {}, {"00998": "指數／主題"}) == "主題型"
    assert fp.etf_type("00997", "測試正2", {}, {"00997": "槓桿反向"}) == "槓桿反向"
    assert fp.stock_ind("2603", {}, {"2603": "航運業"}) == "航運"
    assert fp.stock_ind("9999", {}, {"9999": "觀光餐旅"}) == "觀光餐旅"


def test_popular_dump_round_trips():
    d = fp.build(RAW, OLD, UNI, "2026-12-02")
    assert json.loads(fp.dump(d)) == d


def test_og_cards_exist_for_every_public_page():
    for name in build_site.META:
        if name in build_site.UNLISTED:
            continue
        assert (ROOT / "web" / "og" / f"{build_site.og_name(name)}.jpg").exists(), name
    assert build_site.og_image("x.html", build_site.SITE_URL + "s/2330.html") == "og/s.jpg"
    assert build_site.og_image("x.html", build_site.SITE_URL + "day/2026-12-01.html") == "og/day.jpg"
    assert build_site.og_image("nope.html", build_site.SITE_URL + "nope.html") == "og.png"


def test_english_pages():
    pages = build_site.en_pages()
    assert set(pages) == {"en/about.html", "en/charter.html", "en/exam.html"}
    for rel, html in pages.items():
        assert html.startswith('<!doctype html>\n<html lang="en">')
        assert 'hreflang="zh-Hant"' in html and 'hreflang="en"' in html
        assert "not investment advice" in html and f"og/{build_site.og_name(rel)}.jpg" in html
    assert "Chinese text applies" in pages["en/charter.html"]   # 正本是中文
    assert 'hreflang="en"' in build_site.head("charter.html", "<style></style>")
    assert 'hreflang="en"' not in build_site.head("market.html", "<style></style>")
