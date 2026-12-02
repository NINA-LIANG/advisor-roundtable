"""CR-019：危機轉介固定文字、值勤紀錄、分享列、RSS、意見箱"""
import json
import re
import xml.etree.ElementTree as ET

import build_site

ROOT = build_site.ROOT
CRISIS = json.loads((ROOT / "knowledge" / "crisis.zh.json").read_text(encoding="utf-8"))


def test_crisis_cards_are_complete_and_name_165_and_foi():
    keys = [c["key"] for c in CRISIS["cards"]]
    assert keys == ["fraud", "debt", "distress"]
    for c in CRISIS["cards"]:
        assert c["title"] and c["body"] and c["triggers"], c["key"]
        assert all(k in CRISIS["contacts"] for k in c["contacts"]), c["key"]
    tels = {t["tel"] for t in CRISIS["contacts"].values()}
    assert {"165", "0800-789-885", "1925"} <= tels
    fraud = next(c for c in CRISIS["cards"] if c["key"] == "fraud")
    assert "165" in fraud["contacts"]
    debt = next(c for c in CRISIS["cards"] if c["key"] == "debt")
    assert "foi" in debt["contacts"] and "借錢投資" in debt["triggers"]


def test_crisis_text_is_fixed_not_generated():
    """憲章第四條：顯示的字全部從 crisis.zh.json 來，用 textContent 放進畫面（不組 HTML、不呼叫任何模型）"""
    js = (ROOT / "web" / "_shared.js").read_text(encoding="utf-8")
    block = js[js.index("// CR-019 危機轉介"):js.index("// CR-019 分享")]
    assert "innerHTML" not in block and "fetch(" not in block
    assert "textContent=c.title" in block and "textContent=c.body" in block


def test_every_listed_page_carries_crisis_data_and_share_bar():
    out, _ = build_site.pages()
    for name, html in out.items():
        if name == "study.html":
            assert "__CRISIS__" not in html  # 實驗頁不套全站元件
            continue
        assert "window.__CRISIS__=" in html, name
        if name in build_site.UNLISTED:
            assert 'class="sharebar"' not in html, name
        else:
            assert 'class="sharebar"' in html and "social-plugins.line.me" in html, name
    assert "help.html" in out["market.html"] and "feedback.html" in out["market.html"]


def test_duty_page_builds_with_or_without_data(tmp_path, monkeypatch):
    out, _ = build_site.pages()
    assert "/*DUTY*/" not in out["duty.html"] and "理專今天做了什麼" in out["duty.html"]
    monkeypatch.setattr(build_site, "optional_json", lambda name, default: json.dumps(default))
    assert "const D=null" in build_site.new_pages({"steps": {}})["duty.html"]


def test_duty_rows_use_taipei_time_and_post_names():
    import fetch_duty
    raw = [{"name": "daily-update", "event": "schedule", "status": "completed", "conclusion": "failure",
            "run_started_at": "2026-12-01T10:50:00Z", "updated_at": "2026-12-01T11:03:00Z", "html_url": "u"},
           {"name": "smoke", "event": "workflow_run", "status": "in_progress", "conclusion": None,
            "run_started_at": "2026-12-01T16:30:00Z", "updated_at": "2026-12-01T16:31:00Z", "html_url": "v"}]
    d = fetch_duty.build(raw, "2026-12-02")
    assert [x["date"] for x in d["days"]] == ["2026-12-02", "2026-12-01"]  # 16:30 UTC 是台北隔天 00:30
    r = d["days"][1]["runs"][0]
    assert (r["t"], r["post"], r["ev"], r["state"], r["min"]) == ("18:50", "每日更新", "排程", "failure", 13)
    assert d["days"][0]["runs"][0]["state"] == "in_progress" and d["days"][0]["runs"][0]["min"] is None


def test_feed_is_valid_atom():
    root = ET.fromstring(build_site.feed())
    ns = "{http://www.w3.org/2005/Atom}"
    entries = root.findall(f"{ns}entry")
    assert entries and all(e.find(f"{ns}updated").text for e in entries)
    dates = [e.find(f"{ns}updated").text for e in entries]
    assert dates == sorted(dates, reverse=True)
    out, _ = build_site.pages()
    assert 'type="application/atom+xml"' in build_site.head("index.html", "<style></style>")


def test_feedback_button_only_when_form_url_set(monkeypatch):
    assert "意見表準備中" in build_site.new_pages({})["feedback.html"]
    monkeypatch.setattr(build_site, "FEEDBACK_URL", "https://forms.gle/example")
    html = build_site.new_pages({})["feedback.html"]
    assert 'href="https://forms.gle/example"' in html and "意見表準備中" not in html
