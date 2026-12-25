"""CR-062：個股面額變更、減資要還原歷史股價（6949 沛爾*-創 2026-09-07 一股換 20 股）"""
import datetime as dt
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_twse  # noqa: E402
import validate_data  # noqa: E402

RAW_6949 = [354.5, 443.0, 660.0, 545.0, 860.0, 669.0, 886.0, 1010.0, 1235.0, 50.8, 37.7, 36.95]
DATES = ["20251222", "20260122", "20260223", "20260323", "20260422", "20260522", "20260622", "20260722", "20260824",
         "20260922", "20261022", "20261123"]
PAR = {"stat": "OK", "fields": ["恢復買賣日期", "股票代號", "名稱", "停止買賣前收盤價格", "恢復買賣參考價", "漲停價格"],
       "data": [["115/09/07", "6949", "沛爾*-創", "1,490.00", "74.50", "81.90"]]}
CUT = {"stat": "OK", "fields": ["恢復買賣日期", "股票代號", "名稱", "停止買賣前收盤價格", "恢復買賣參考價", "減資原因"],
       "data": [["115/10/12", "1111", "減資股", "10.00", "20.00", "彌補虧損"]]}
NONE = {"stat": "很抱歉，沒有符合條件的資料!"}


def fake_site(par=PAR, cut=CUT, history=True):
    """證交所：6949 在 9/7 變更面額、1111 在 10/12 減資、2330 沒有事件"""
    def get(url):
        if "STOCK_DAY_AVG_ALL" in url:
            return []
        if "STOCK_DAY_ALL" in url:
            return [{"Code": c, "Name": n, "TradeValue": "500000000", "ClosingPrice": p, "Change": "0", "Date": "1151222"}
                    for c, n, p in (("6949", "沛爾*-創", "39.05"), ("1111", "減資股", "21"), ("2330", "台積電", "2450"))]
        if "BWIBBU_ALL" in url:
            return [{"Code": "2330", "PEratio": "28.1", "DividendYield": "0.9", "PBratio": "9.7"}]
        if "t187ap03_L" in url:
            return []
        for key, table in (("TWTB8U", par), ("TWTAUU", cut)):
            if key in url:
                if table is None:
                    raise urllib.error.URLError("Connection refused")
                return table
        if "TWT49U" in url and history:
            return {"fields": ["資料日期", "股票代號", "除權息前收盤價", "除權息參考價", "權值+息值", "權/息"], "data": []}
        raise urllib.error.URLError("Connection refused")
    return get


def run(monkeypatch, tmp_path, get, prev=None, events=None):
    for name in ("OUT", "CLOSES", "EVENTS"):
        monkeypatch.setattr(fetch_twse, name, tmp_path / f"{name}.json", raising=False)
    if prev:
        (tmp_path / "OUT.json").write_text(json.dumps(prev), encoding="utf-8")
    if events is not None:
        (tmp_path / "EVENTS.json").write_text(json.dumps(events), encoding="utf-8")

    def history(asof):
        if prev:
            raise urllib.error.URLError("Connection refused")
        return list(DATES), [{"6949": v, "1111": 10.0 if d < "20261012" else 20.0, "2330": 1000.0 + i}
                             for i, (d, v) in enumerate(zip(DATES, RAW_6949))]
    monkeypatch.setattr(fetch_twse, "get", get)
    monkeypatch.setattr(fetch_twse, "month_history", history)
    monkeypatch.setattr(fetch_twse, "MIN_STOCKS", 1)
    monkeypatch.setattr(fetch_twse, "MIN_ETFS", 0)
    monkeypatch.setattr(fetch_twse.time, "sleep", lambda s: None)
    real = fetch_twse.latest_day_all
    monkeypatch.setattr(fetch_twse, "latest_day_all", lambda: real(today=dt.date(2026, 12, 22)))
    fetch_twse.main()
    return {s["c"]: s for s in json.loads((tmp_path / "OUT.json").read_text(encoding="utf-8"))["stocks"]}


def test_par_value_change_and_capital_reduction_are_adjusted(monkeypatch, tmp_path):
    s = run(monkeypatch, tmp_path, fake_site())
    assert s["6949"]["m"] == pytest.approx([v / 20 for v in RAW_6949[:9]] + RAW_6949[9:], abs=0.006)
    assert s["1111"]["m"] == [20.0] * 12
    assert s["2330"]["m"] == [1000.0 + i for i in range(12)]  # 沒有事件的股票一個數字都不變


def test_known_events_are_used_when_the_exchange_is_down(monkeypatch, tmp_path):
    seed = {"asof": None, "events": [{"c": "6949", "d": "20260907", "k": "面額變更", "pre": 1490, "ref": 74.5}]}
    s = run(monkeypatch, tmp_path, fake_site(par=None), events=seed)
    assert s["6949"]["m"][8] == 61.75
    assert json.loads((tmp_path / "EVENTS.json").read_text(encoding="utf-8"))["asof"] is None  # 沒查成功就不更新查詢日


def test_unknown_split_is_left_out_instead_of_scored(monkeypatch, tmp_path):
    """事件表沒有、端點也連不上：1235 → 50.8 每天跌停也到不了，不能拿去算分"""
    s = run(monkeypatch, tmp_path, fake_site(par=None))
    assert "6949" not in s and "2330" in s


def test_events_are_saved_for_the_next_run(monkeypatch, tmp_path):
    run(monkeypatch, tmp_path, fake_site())
    d = json.loads((tmp_path / "EVENTS.json").read_text(encoding="utf-8"))
    assert d["asof"] == "2026-12-22"
    assert [(e["c"], e["d"], e["ref"]) for e in d["events"]] == [("6949", "20260907", 74.5), ("1111", "20261012", 20.0)]


def test_reused_history_gets_events_after_the_previous_file(monkeypatch, tmp_path):
    """沿用上一份月收盤時：上一份之後才發生的事件要補上，上一份已經還原過的不能再還原一次"""
    prev = {"asof": "2026-12-18", "dates": DATES + ["20261218"], "etfs": [], "stocks": [
        {"c": "6949", "m": [17.72] * 12}, {"c": "1111", "m": [10.0] * 12}, {"c": "2330", "m": [1000.0] * 12}]}
    cut = {**CUT, "data": [["115/12/21", "1111", "減資股", "10.00", "20.00", "彌補虧損"]]}
    s = run(monkeypatch, tmp_path, fake_site(cut=cut, history=False), prev=prev)
    assert s["6949"]["m"] == [17.72] * 12 and s["1111"]["m"] == [20.0] * 12 and s["2330"]["m"] == [1000.0] * 12


def test_moving_average_is_adjusted_too():
    store = {"dates": [f"2026-08-{d}" for d in range(17, 27)] + ["2026-09-07"], "c": {"6949": [1490.0] * 10 + [74.5]}}
    assert fetch_twse.moving_avg(store, "6949", [("20260907", 0.05)]) == 74.5
    assert fetch_twse.moving_avg(store, "6949") == round((14900 + 74.5) / 11, 2)


def test_empty_table_is_ok_but_unknown_format_raises(monkeypatch):
    monkeypatch.setattr(fetch_twse, "get", lambda url: NONE)
    monkeypatch.setattr(fetch_twse.time, "sleep", lambda s: None)
    assert fetch_twse.price_events("20251222", "20261222") == []
    monkeypatch.setattr(fetch_twse, "get", lambda url: {"stat": "OK", "fields": ["改名了"], "data": [["x"]]})
    with pytest.raises(ValueError):
        fetch_twse.price_events("20251222", "20261222")


def test_committed_ledger_has_6949():
    d = json.loads((ROOT / "data" / "price_events.json").read_text(encoding="utf-8"))
    e = next(x for x in d["events"] if x["c"] == "6949")
    assert (e["d"], e["pre"], e["ref"]) == ("20260907", 1490, 74.5)


def test_status_page_warns_when_events_were_not_checked():
    assert validate_data.events_warning({"asof": "2026-12-22"}, dt.date(2026, 12, 23)) == []
    assert "2026-12-01" in validate_data.events_warning({"asof": "2026-12-01"}, dt.date(2026, 12, 23))[0]
    assert validate_data.events_warning({"asof": None}, dt.date(2026, 12, 23))
