"""OpenAPI 停更時改用證交所網站（2026-10 OpenAPI 停在 10/22 好幾天，網站股價跟著停）"""

import datetime as dt

import fetch_twse

OPENAPI_ROWS = [{"Code": "2330", "Name": "台積電", "TradeValue": "71537000000", "ClosingPrice": "2385.00",
                 "Change": "-35.0000", "Date": "1151022"}]
FIELDS = ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價",
          "漲跌(+/-)", "漲跌價差", "最後揭示買價", "最後揭示買量", "最後揭示賣價", "最後揭示賣量", "本益比"]


def mi_index(close, sign):
    row = ["2330", "台積電 ", "30,000,000", "90,000", "72,450,000,000", "2,400.00", "2,425.00", "2,390.00",
           close, f"<p style= color:red>{sign}</p>", "15.00", "", "", "", "", "28.10"]
    return {"stat": "OK", "tables": [{"title": "每日收盤行情", "fields": FIELDS, "data": [row]}]}


def fake_get(site, openapi_down=False):
    """site：{YYYYMMDD: MI_INDEX 回應}；沒列出的日期當作休市"""
    calls = []

    def get(url):
        calls.append(url)
        if "STOCK_DAY_ALL" in url:
            if openapi_down:
                raise ValueError("Expecting value: line 1 column 1 (char 0)")
            return OPENAPI_ROWS
        if "MI_INDEX" in url:
            return site.get(url.rsplit("date=", 1)[1], {"stat": "很抱歉，沒有符合條件的資料!"})
        raise AssertionError(url)
    return get, calls


def test_uses_site_when_openapi_is_stale(monkeypatch):
    get, _ = fake_get({"20261027": mi_index("2,410.00", "-")})
    monkeypatch.setattr(fetch_twse, "get", get)
    monkeypatch.setattr(fetch_twse.time, "sleep", lambda s: None)
    rows, asof, from_site = fetch_twse.latest_day_all(today=dt.date(2026, 10, 27))
    assert from_site and asof == dt.date(2026, 10, 27)
    r = rows[0]
    assert (r["Code"], r["Name"], r["ClosingPrice"], r["Change"], r["Date"]) == ("2330", "台積電", "2410.00", "-15.00", "1151027")
    assert fetch_twse.num(r["TradeValue"]) == 72450000000


def test_walks_back_past_holidays_and_before_close(monkeypatch):
    # 今天還沒收盤（網站沒資料），往回找到前一個交易日
    get, calls = fake_get({"20261026": mi_index("2,425.00", "+")})
    monkeypatch.setattr(fetch_twse, "get", get)
    monkeypatch.setattr(fetch_twse.time, "sleep", lambda s: None)
    rows, asof, _ = fetch_twse.latest_day_all(today=dt.date(2026, 10, 27))
    assert asof == dt.date(2026, 10, 26) and rows[0]["Change"] == "15.00"


def test_keeps_openapi_when_it_is_current(monkeypatch):
    get, calls = fake_get({})
    monkeypatch.setattr(fetch_twse, "get", get)
    rows, asof, from_site = fetch_twse.latest_day_all(today=dt.date(2026, 10, 22))
    assert not from_site and asof == dt.date(2026, 10, 22) and rows is OPENAPI_ROWS
    assert not any("MI_INDEX" in u for u in calls)


def test_keeps_openapi_when_site_has_nothing_newer(monkeypatch):
    get, _ = fake_get({})
    monkeypatch.setattr(fetch_twse, "get", get)
    monkeypatch.setattr(fetch_twse.time, "sleep", lambda s: None)
    rows, asof, from_site = fetch_twse.latest_day_all(today=dt.date(2026, 10, 25))
    assert not from_site and asof == dt.date(2026, 10, 22)


def test_site_bwibbu_matches_openapi_keys(monkeypatch):
    resp = {"stat": "OK", "fields": ["證券代號", "證券名稱", "收盤價", "殖利率(%)", "股利年度", "本益比", "股價淨值比", "財報年/季"],
            "data": [["2330", "台積電", "2410.00", "0.91", "114", "27.90", "9.70", "115/2"]]}
    monkeypatch.setattr(fetch_twse, "get", lambda url: resp)
    bw = fetch_twse.site_bwibbu(dt.date(2026, 10, 27))
    assert bw == {"2330": {"PEratio": "27.90", "DividendYield": "0.91", "PBratio": "9.70"}}


def test_openapi_down_falls_back_to_site(monkeypatch):
    get, _ = fake_get({"20261027": mi_index("2,410.00", "-")}, openapi_down=True)
    monkeypatch.setattr(fetch_twse, "get", get)
    monkeypatch.setattr(fetch_twse.time, "sleep", lambda s: None)
    rows, asof, from_site = fetch_twse.latest_day_all(today=dt.date(2026, 10, 27))
    assert from_site and asof == dt.date(2026, 10, 27) and rows[0]["ClosingPrice"] == "2410.00"


def test_openapi_down_and_site_empty_raises(monkeypatch):
    get, _ = fake_get({}, openapi_down=True)
    monkeypatch.setattr(fetch_twse, "get", get)
    monkeypatch.setattr(fetch_twse.time, "sleep", lambda s: None)
    try:
        fetch_twse.latest_day_all(today=dt.date(2026, 10, 27))
    except RuntimeError:
        return
    raise AssertionError("應該要失敗，讓步驟顯示紅燈")


def test_trading_day_near_spans_lunar_new_year(monkeypatch):
    """CR-015：2026 年農曆年封關超過一週，往回抓 9 個月前的收盤時不可因此整支失敗"""
    open_day = dt.date(2026, 2, 23)
    monkeypatch.setattr(fetch_twse, "month_close", lambda d: {"2330": 1800.0} if d >= open_day else {})
    monkeypatch.setattr(fetch_twse.time, "sleep", lambda s: None)
    d, closes = fetch_twse.trading_day_near(dt.date(2026, 2, 12))
    assert d == open_day and closes == {"2330": 1800.0}


# ---- CR-017：證交所網站連不上時，沿用上一份月收盤，只更新最新收盤 ----
import json  # noqa: E402
import urllib.error  # noqa: E402

import pytest  # noqa: E402

PREV_DATES = [f"2025{m:02d}27" for m in (11, 12)] + [f"2026{m:02d}27" for m in range(1, 11)] + ["20261127"]


def prev_file(tmp_path, asof="2026-11-27"):
    prev = {"asof": asof, "dates": PREV_DATES,
            "stocks": [{"c": "2330", "n": "台積電", "p": 2400.0, "m": [1000.0 + i for i in range(12)], "i": "24"}],
            "etfs": [{"c": "0050", "n": "元大台灣50", "p": 70.0, "m": [50.0 + i for i in range(12)], "i": "ETF",
                      "t": "市值型", "cd": 1.2}]}
    out = tmp_path / "tw.json"
    out.write_text(json.dumps(prev, ensure_ascii=False), encoding="utf-8")
    return out


def site_down_get(url):
    """OpenAPI 正常、證交所網站（MI_INDEX、TWT49U）全部拒絕連線：2026-12-01 實際發生的情形"""
    if "STOCK_DAY_ALL" in url and "AVG" not in url:
        return [{"Code": "2330", "Name": "台積電", "TradeValue": "71537000000", "ClosingPrice": "2450.00",
                 "Change": "50.0000", "Date": "1151201"},
                {"Code": "0050", "Name": "元大台灣50", "TradeValue": "9000000000", "ClosingPrice": "72.00",
                 "Change": "1.0000", "Date": "1151201"}]
    if "STOCK_DAY_AVG_ALL" in url:
        return []
    if "BWIBBU_ALL" in url:
        return [{"Code": "2330", "PEratio": "28.1", "DividendYield": "0.9", "PBratio": "9.7"}]
    if "t187ap03_L" in url:
        return [{"公司代號": "2330", "產業別": "24"}]
    raise urllib.error.URLError("[Errno 111] Connection refused")


def run_main(monkeypatch, out, today):
    monkeypatch.setattr(fetch_twse, "OUT", out)
    monkeypatch.setattr(fetch_twse, "get", site_down_get)
    monkeypatch.setattr(fetch_twse, "MIN_STOCKS", 1)
    monkeypatch.setattr(fetch_twse, "MIN_ETFS", 1)
    monkeypatch.setattr(fetch_twse.time, "sleep", lambda s: None)
    real = fetch_twse.latest_day_all
    monkeypatch.setattr(fetch_twse, "latest_day_all", lambda: real(today=today))
    fetch_twse.main()
    return json.loads(out.read_text(encoding="utf-8"))


def test_site_down_keeps_month_history_and_updates_latest_close(monkeypatch, tmp_path):
    out = prev_file(tmp_path)
    d = run_main(monkeypatch, out, dt.date(2026, 12, 1))
    assert d["asof"] == "2026-12-01" and d["m_asof"] == "2026-11-27"
    assert d["dates"] == PREV_DATES[:12] + ["20261201"]
    s, e = d["stocks"][0], d["etfs"][0]
    assert (s["p"], s["m"], s["pe"]) == (2450.0, [1000.0 + i for i in range(12)], 28.1)
    assert (e["p"], e["cd"], e["dy"]) == (72.0, 1.2, round(1.2 / 72 * 100, 2))


def test_site_down_with_stale_previous_file_still_fails(monkeypatch, tmp_path):
    out = prev_file(tmp_path, asof="2026-10-01")
    with pytest.raises(urllib.error.URLError):
        run_main(monkeypatch, out, dt.date(2026, 12, 1))
    assert json.loads(out.read_text(encoding="utf-8"))["asof"] == "2026-10-01"  # 舊檔不動
