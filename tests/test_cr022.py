"""CR-022：心情對應、理專週觀察、研究室個案文章"""
import json
import re

import build_site
import weekly_notes

ROOT = build_site.ROOT


def test_moods_are_fixed_have_books_and_all_six_voices():
    m = build_site.moods()
    keys = [a["key"] for a in m["adv"]]
    assert len(keys) == 6
    for x in m["moods"]:
        assert x["book"] in m["books"], x["key"]
        assert set(x["say"]) == set(keys), x["key"]
        # 只談心態：不能出現任何股票代號
        assert not re.search(r"\b\d{4,6}[A-Z]?\b", json.dumps(x["say"], ensure_ascii=False)), x["key"]
    help_keys = {c["key"] for c in json.loads((ROOT / "knowledge" / "crisis.zh.json").read_text(encoding="utf-8"))["cards"]}
    assert all(x.get("help", "debt") in help_keys for x in m["moods"])


def test_weekly_notes_count_without_naming_stocks_or_ranking():
    w = build_site.weekly()
    assert w, "每日存檔應該至少有一週"
    for wk in w:
        assert len(wk["items"]) == 6
        for it in wk["items"]:
            assert not re.search(r"\d{4}\s", it["text"]) or "上班" in it["text"]
            assert "報酬" not in it["text"] and "第一名" not in it["text"]
    assert weekly_notes.week_of("2026-11-27") == "2026-W48"


def test_academy_numbers_follow_repo():
    html = build_site.academy()
    assert "__" not in re.sub(r"<[^>]+>", "", html).replace("__init__", "")
    log = (ROOT / "docs" / "變更紀錄.md").read_text(encoding="utf-8")
    n = len(re.findall(r"^\| CR-\d{3} \|", log, re.M))
    assert f"（{n} 張變更單）" in html and "待需求者與指導教授審閱" in html
