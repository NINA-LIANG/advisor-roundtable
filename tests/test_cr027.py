"""CR-027：全面健康檢查（2026-12-02）的錯誤修正"""
import datetime as dt
import json
from pathlib import Path

import site_pages
import validate_data

ROOT = Path(__file__).resolve().parent.parent


def test_stock_pages_survive_missing_change(monkeypatch):
    """2026-12-02 兩次每日更新都在「重建網站」當掉：上市櫃清單有收盤價但漲跌是空的（None），
    個股頁算漲跌幅時 None / 數字 → TypeError，整個網站停在 11/27 的資料。"""
    uni = json.loads((ROOT / "data" / "universe.json").read_text(encoding="utf-8"))
    s, t = list(uni["stock"][0]), list(uni["etf"][0])
    s[5], t[5] = None, None
    uni["stock"][0], uni["etf"][0] = s, t
    real = site_pages.js
    monkeypatch.setattr(site_pages, "js", lambda p, d=None: uni if p == "data/universe.json" else real(p, d))
    out = site_pages.stock_pages()
    for code in (s[0], t[0]):
        body = out[f"s/{code}.html"][4]
        assert "<small>漲跌</small><b>—（—）</b>" in body


def _tw(tmp_path, asof):
    (tmp_path / "data").mkdir(exist_ok=True)
    src = json.loads((ROOT / "data" / "tw.json").read_text(encoding="utf-8"))
    src["asof"] = asof
    (tmp_path / "data" / "tw.json").write_text(json.dumps(src, ensure_ascii=False), encoding="utf-8")


def test_tw_stale_by_trading_days_is_warned(tmp_path):
    """tw.json 停在 11/27（星期五），到 12/02（星期二）已漏掉 11/30、12/01 兩個交易日，
    舊規則只看日曆天（5 天、門檻 5 天）所以資料狀態頁還是綠的。"""
    _tw(tmp_path, "2026-11-27")
    row = validate_data.tw_staleness("2026-11-27", dt.date(2026, 12, 2))
    assert row and "2 個交易日" in row
    # 週末不算：星期五的資料到星期一還沒更新不警告
    assert validate_data.tw_staleness("2026-11-27", dt.date(2026, 11, 30)) == ""
    assert validate_data.tw_staleness("2026-11-27", dt.date(2026, 12, 1)) == ""


def test_weekly_exam_input_not_interpolated_into_shell():
    """手動補考的週次是使用者輸入，不直接嵌進 shell 指令，改用環境變數傳入"""
    y = (ROOT / ".github" / "workflows" / "weekly-exam.yml").read_text(encoding="utf-8")
    run_lines = [l for l in y.splitlines() if "inputs.week" in l]
    assert run_lines and all("WEEK:" in l for l in run_lines), run_lines
