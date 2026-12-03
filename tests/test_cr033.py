"""CR-033：月均價改成最近 20 個交易日收盤平均，不再用證交所「本月到今天」的月平均價。

2026-12-01（12 月第一個交易日）證交所 STOCK_DAY_AVG_ALL 的月平均價只算了 12/01 一天，
319 檔月均價全部等於收盤，技術派的月線乖離全部是 0%（台積電 2280 = 2280）。
"""

import fetch_twse


def rows(**closes):
    return [{"Code": c.lstrip("_"), "ClosingPrice": str(p)} for c, p in closes.items()]


def build(days):
    store = {}
    for day, r in days:
        store = fetch_twse.update_closes(store, day, r)
    return store


def test_first_trading_day_of_month_is_not_just_today():
    # 11 月 13 個交易日台積電都在 2100～2200，12/01 收 2280：月均價不能等於 2280
    nov = [f"2026-11-{d:02d}" for d in (3, 4, 5, 6, 9, 10, 11, 12, 13, 16, 17, 18, 19)]
    days = [(d, rows(_2330=2100 + i * 8, _0050=95)) for i, d in enumerate(nov)]
    store = build(days + [("2026-12-01", rows(_2330=2280, _0050=97.9))])
    ma = fetch_twse.moving_avg(store, "2330")
    assert ma is not None and ma != 2280
    assert abs(ma - (sum(2100 + i * 8 for i in range(13)) + 2280) / 14) < 0.01
    assert 2280 / ma - 1 > 0.03  # 乖離是正的，而不是 0%


def test_keeps_only_last_20_trading_days_within_a_month():
    days = [(f"2026-11-{d:02d}", rows(_2330=d)) for d in range(1, 31)]
    store = build(days)
    assert len(store["dates"]) == 20 and store["dates"][-1] == "2026-11-30"
    assert fetch_twse.moving_avg(store, "2330") == sum(range(11, 31)) / 20
    # 中間漏跑很多天時，不拿一個多月前的收盤來湊
    store = build([("2026-10-01", rows(_2330=1)), ("2026-10-02", rows(_2330=1)), ("2026-11-20", rows(_2330=5))])
    assert store["dates"] == ["2026-11-20"]


def test_too_few_days_returns_none_so_caller_falls_back():
    store = build([(f"2026-12-0{d}", rows(_2330=2280)) for d in range(1, 6)])
    assert fetch_twse.moving_avg(store, "2330") is None
    assert fetch_twse.moving_avg(store, "9999") is None


def test_rerun_same_day_overwrites_and_older_day_is_ignored():
    store = build([("2026-12-01", rows(_2330=2280)), ("2026-12-01", rows(_2330=2290))])
    assert store["dates"] == ["2026-12-01"] and store["c"]["2330"] == [2290.0]
    store = fetch_twse.update_closes(store, "2026-11-27", rows(_2330=1))
    assert store["dates"] == ["2026-12-01"] and store["c"]["2330"] == [2290.0]


def test_skips_warrants_and_missing_prices():
    store = build([("2026-12-01", rows(_2330=2280, _030001=1.2, _00878=22.1, _2317="--"))])
    assert set(store["c"]) == {"2330", "00878"}


def test_new_stock_gets_none_for_earlier_days():
    store = build([("2026-12-01", rows(_2330=1)), ("2026-12-02", rows(_2330=1, _7777=50))])
    assert store["c"]["7777"] == [None, 50.0]
