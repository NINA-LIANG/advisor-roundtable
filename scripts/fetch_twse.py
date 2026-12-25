"""從臺灣證券交易所公開資料產生 data/tw.json，供網頁的六位理專選股使用。

用法：python scripts/fetch_twse.py
輸出：data/tw.json
  {"asof": "YYYY-MM-DD", "dates": [13 個月份日期], "stocks": [
    {"c": 代號, "n": 名稱, "i": 產業別代碼, "p": 收盤, "chg": 漲跌%, "tv": 成交值(億),
     "ma": 月均價, "pe": 本益比, "dy": 殖利率%, "pb": 淨值比, "m": [過去 12 個月的月收盤，舊到新]}],
   "ind_pe": {產業別代碼: {"med": 中位數, "n": 檔數}}, "mkt_pe": 全市場本益比中位數}

資料來源（皆為免費、免金鑰）：
  openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL      個股當日成交
  openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_AVG_ALL  個股收盤與月平均價
  openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL         本益比、殖利率、淨值比
  openapi.twse.com.tw/v1/opendata/t187ap03_L               上市公司基本資料（產業別）
  www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX            指定日期的全市場收盤（取月收盤；失敗改用舊網址 exchangeReport/）
  www.twse.com.tw/rwd/zh/exRight/TWT49U                    除權息計算結果（ETF 配息與還原股價）
  www.twse.com.tw/rwd/zh/change/TWTB8U                     變更股票面額恢復買賣參考價（CR-062）
  www.twse.com.tw/rwd/zh/reducation/TWTAUU                 減資恢復買賣參考價（CR-062；網址就是這樣拼）
  www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d            指定日期的本益比、殖利率、淨值比（同上）
OpenAPI 偶爾會停在某一天好幾天不更新（2026-10 曾停在 10/22），這時改用證交所網站的 MI_INDEX、BWIBBU_d 補上最新交易日。
個股：成交值超過 1 億元、代號為四碼數字的普通股。
同業本益比中位數（ind_pe、mkt_pe）用全部上市普通股計算，不受成交值門檻影響；成交值門檻只決定推薦名單，
不決定比較基準，否則同一產業的樣本會隨每天的成交量變動（例：汽車類曾只剩兩檔，取到 341 倍那一檔）。
ETF：代號 00 開頭、成交值超過 3000 萬元，另存在 "etfs"，多了 "t"（類型）與 "cd"（近一年配息）。
月收盤 "m" 已依除權息還原，讓報酬與均值不會因配息而失真。
CR-017：證交所網站連不上、抓不到月收盤時，沿用上一份的 "m" 與 "cd"，只更新最新收盤，並多寫 "m_asof"（月收盤是哪天那份算的）。
CR-033：月均價 "ma" 改成「最近 20 個交易日收盤平均」。原本直接用 STOCK_DAY_AVG_ALL 的「月平均價」，
那其實是「本月到今天為止」的平均，每月第一個交易日只有一天，月均價就等於收盤、月線乖離全部變成 0%
（2026-12-01 全部 319 檔都是這樣）。每天的收盤另存在 data/closes.json（最近 20 個交易日），
滿 10 天才用自己算的平均；不滿 10 天（新上市或剛開始累積）才退回證交所的月平均價。
CR-062：個股面額變更與減資也要還原（6949 一股換 20 股沒還原，1235 元變 50.3 元，動能與量化兩派的分數因此算錯）。
事件存在 data/price_events.json，證交所連不上時沿用；還原後仍有不可能的跳動，這檔就不列入，不拿錯的價格算分。
"""

import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

from net import fetch

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "tw.json"
CLOSES = ROOT / "data" / "closes.json"
EVENTS = ROOT / "data" / "price_events.json"
THRESHOLDS = json.loads((ROOT / "knowledge" / "governance" / "contracts.json").read_text(encoding="utf-8"))["thresholds"]
MA_DAYS = 20  # 月線：最近 20 個交易日
MA_MIN_DAYS = 10  # 少於 10 天就不算，避免又出現「只有一天的月均價」
MA_SPAN = 31  # 中間漏跑幾天時，也不拿超過一個月前的收盤來湊
OPENAPI = "https://openapi.twse.com.tw/v1"
MIN_TV = 1e8
MIN_TV_ETF = 3e7
MIN_STOCKS = 200  # 平常約 320 檔
MIN_ETFS = 20  # 平常約 80 檔
TPE = dt.timezone(dt.timedelta(hours=8))


def get(url):
    return json.loads(fetch(url).decode("utf-8"))


def site_get(name, query):
    """證交所網站的盤後資料：先用現行網址 /rwd/zh/afterTrading/，失敗再用舊網址 /exchangeReport/（CR-034）"""
    try:
        return get(f"https://www.twse.com.tw/rwd/zh/afterTrading/{name}?{query}")
    except Exception as e:  # noqa: BLE001
        print(f"retry 舊網址 {name}（{e}）", file=sys.stderr)
        return get(f"https://www.twse.com.tw/exchangeReport/{name}?{query}")


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except ValueError:
        return None


def roc_date(s):
    y, m, d = re.findall(r"\d+", s)
    return f"{int(y) + 1911}{int(m):02d}{int(d):02d}"


def dividends(start, end):
    """回傳 ({代號: [(除權息日, 還原係數)]}, {代號: 期間內現金股利合計})。"""
    d = get(f"https://www.twse.com.tw/rwd/zh/exRight/TWT49U?response=json&startDate={start}&endDate={end}")
    f = d["fields"]
    di, ci, pre, ref, val, kind = (f.index(k) for k in ("資料日期", "股票代號", "除權息前收盤價", "除權息參考價", "權值+息值", "權/息"))
    events, cash = {}, {}
    for r in d.get("data", []):
        day, code = roc_date(r[di]), r[ci]
        if num(r[pre]) and num(r[ref]):
            events.setdefault(code, []).append((day, num(r[ref]) / num(r[pre])))
        if r[kind] == "息":
            cash[code] = cash.get(code, 0) + (num(r[val]) or 0)
    return events, cash


def price_events(start, end):
    """CR-062：個股面額變更與減資，回傳 [{"c": 代號, "d": 恢復買賣日, "k": 種類, "pre": 停止買賣前收盤, "ref": 恢復買賣參考價}]。

    期間內沒有事件時證交所不給欄位，只回「沒有符合條件的資料」；欄位改名則丟例外，不能當成沒有事件。
    """
    out = []
    for path, kind in (("change/TWTB8U", "面額變更"), ("reducation/TWTAUU", "減資")):
        d = get(f"https://www.twse.com.tw/rwd/zh/{path}?response=json&startDate={start}&endDate={end}")
        time.sleep(3)  # 證交所網站有頻率限制
        f = d.get("fields") or []
        if not f and not d.get("data") and "沒有符合" in str(d.get("stat")):
            continue
        cols = [next((i for i, x in enumerate(f) if k in x), None) for k in ("恢復買賣日期", "代號", "停止買賣前收盤", "恢復買賣參考價")]
        if None in cols:
            raise ValueError(f"{path} 的欄位看不懂：{d.get('stat')} {f}")
        for r in d.get("data") or []:
            day, code, pre, ref = (r[i] for i in cols)
            if num(pre) and num(ref):
                out.append({"c": code.strip(), "d": roc_date(day), "k": kind, "pre": num(pre), "ref": num(ref)})
    return out


def merge_events(ledger, fresh):
    """同一檔同一天以證交所這次給的為準；舊的不刪，端點連不上時才有得用。"""
    table = {(e["c"], e["d"]): e for e in [*ledger, *fresh]}
    return [table[k] for k in sorted(table, key=lambda k: (k[1], k[0]))]


def impossible_jump(seq):
    """一個月內每天漲停或跌停也到不了的跳動（門檻和發佈前檢查共用 contracts.json）"""
    return any(not THRESHOLDS["month_down"] <= y / x <= THRESHOLDS["month_up"] for x, y in zip(seq, seq[1:]))


def etf_type(code, name):
    if code[-1] in "LR" or re.search("正2|反1|反向|槓桿", name):
        return "槓桿反向"
    if code[-1] == "B" or "債" in name:
        return "債券"
    if code[-1] == "U" or re.search("期貨|原油|黃金|白銀|VIX", name):
        return "期貨商品"
    if code[-1] == "A":
        return "主動式高股息" if re.search("高息|股息|收益", name) else "主動式"
    if re.search("美|日本|日經|中國|滬深|印度|越南|全球|標普|S&P|NASDAQ|那斯達克|費城|歐洲|韓|港|上証|深証|恒生|A50|FANG|機器人|資安|富時不動產", name):
        return "海外"
    if re.search("高息|高股息|股息|優息|填息|收益|紅利|息收", name):
        return "高股息"
    if re.search("台灣50|臺灣50|台50|中型100|MSCI|台灣領袖|臺灣領袖|市值", name):
        return "市值型"
    return "主題型"


def adjust(series, dates, evs):
    """把除權息日之前的價格乘上還原係數。"""
    out = []
    for day, v in zip(dates, series):
        f = 1.0
        for ex, k in evs:
            if day < ex:
                f *= k
        out.append(round(v * f, 2))
    return out


def median(a):
    b = sorted(a)
    m = len(b) // 2
    return b[m] if len(b) % 2 else (b[m - 1] + b[m]) / 2


def peer_pe(bw, ind):
    """全部上市普通股（四碼數字、本益比大於 0）的產業本益比中位數與全市場中位數。"""
    groups, every = {}, []
    for code, r in bw.items():
        pe = num(r.get("PEratio"))
        if code.startswith("00") or not (len(code) == 4 and code.isdigit() and pe and pe > 0):
            continue
        groups.setdefault(ind.get(code, "20"), []).append(pe)
        every.append(pe)
    ind_pe = {k: {"med": round(median(v), 2), "n": len(v)} for k, v in sorted(groups.items())}
    return ind_pe, (round(median(every), 2) if every else None)


def close_table(day):
    """證交所網站某天的全市場收盤表，回傳 (欄位, 資料列)；當天休市回傳 ([], [])。"""
    d = site_get("MI_INDEX", f"response=json&type=ALLBUT0999&date={day:%Y%m%d}")
    for t in d.get("tables", []):
        f = t.get("fields", [])
        if "證券代號" in f and "收盤價" in f:
            return f, t.get("data", [])
    return [], []


def month_close(day):
    """回傳 {代號: 收盤}；當天休市時回傳空字典。"""
    f, rows = close_table(day)
    if not f:
        return {}
    ci, pi = f.index("證券代號"), f.index("收盤價")
    return {r[ci]: num(r[pi]) for r in rows if num(r[pi])}


def site_day_all(day):
    """把網站收盤表轉成和 OpenAPI STOCK_DAY_ALL 一樣的欄位；休市回傳空串列。"""
    f, rows = close_table(day)
    if not f:
        return []
    ci, ni, vi, pi, si, di = (f.index(k) for k in ("證券代號", "證券名稱", "成交金額", "收盤價", "漲跌(+/-)", "漲跌價差"))
    roc = f"{day.year - 1911}{day:%m%d}"
    out = []
    for r in rows:
        sign = "-" if "-" in re.sub(r"<[^>]*>", "", str(r[si])) else ""
        out.append({"Code": r[ci].strip(), "Name": r[ni].strip(), "TradeValue": str(r[vi]).replace(",", ""),
                    "ClosingPrice": str(r[pi]).replace(",", ""), "Change": sign + str(r[di]).replace(",", ""),
                    "Date": roc})
    return out


def site_bwibbu(day):
    """證交所網站某天的本益比、殖利率、淨值比，欄位名稱和 OpenAPI BWIBBU_ALL 相同。"""
    d = site_get("BWIBBU_d", f"response=json&date={day:%Y%m%d}&selectType=ALL")
    f = d.get("fields", [])
    if not d.get("data") or "證券代號" not in f:
        return {}
    col = {k: next(i for i, x in enumerate(f) if k in x) for k in ("證券代號", "殖利率", "本益比", "淨值比")}
    return {r[col["證券代號"]].strip(): {"PEratio": r[col["本益比"]], "DividendYield": r[col["殖利率"]],
                                       "PBratio": r[col["淨值比"]]} for r in d["data"]}


def roc_to_date(roc):
    """證交所 OpenAPI 的日期是民國年，例如 1151021"""
    return dt.date(int(roc[:-4]) + 1911, int(roc[-4:-2]), int(roc[-2:]))


def optional(fn, default, what):
    """抓不到也沒關係的資料：失敗時印警告、回傳預設值"""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        print(f"warn  {what}抓取失敗，略過：{e}", file=sys.stderr)
        return default


def latest_day_all(today=None):
    """回傳 (上市全部收盤列, 資料日, 是否改用網站)。OpenAPI 比今天舊或抓不到時，往回找網站上較新的交易日。"""
    today = today or dt.datetime.now(TPE).date()
    try:
        rows = get(f"{OPENAPI}/exchangeReport/STOCK_DAY_ALL")
        asof = roc_to_date(rows[0]["Date"])
    except Exception as e:  # noqa: BLE001  OpenAPI 偶爾回空白內容（2026-10-27 曾發生），改從網站找最近一週
        print(f"warn  OpenAPI STOCK_DAY_ALL 抓取失敗：{e}", file=sys.stderr)
        rows, asof = None, today - dt.timedelta(days=8)
    for back in range((today - asof).days):
        day = today - dt.timedelta(days=back)
        try:
            site = site_day_all(day)
        except Exception as e:  # noqa: BLE001  網站連不上就用 OpenAPI 的
            print(f"warn  證交所網站 {day} 收盤抓取失敗：{e}", file=sys.stderr)
            break
        time.sleep(3)  # 證交所網站有頻率限制
        if site:
            why = f"OpenAPI 停在 {asof}" if rows else "OpenAPI 抓不到"
            print(f"note  {why}，改用證交所網站 {day} 的收盤", file=sys.stderr)
            return site, day, True
    if rows is None:
        raise RuntimeError("OpenAPI 和證交所網站都抓不到最近一週的收盤")
    return rows, asof, False


def trading_day_near(day):
    """從 day 往後找第一個有收盤資料的交易日。

    CR-015（2026-11-14）：原本只往後找 7 天，遇到農曆年封關（2026 年 2 月 12 日起休市超過一週）
    會找不到而整支程式失敗，11/12 起網站股價因此停在 11/11。改為往後找 15 天。
    """
    for ahead in range(15):
        d = day + dt.timedelta(days=ahead)
        closes = month_close(d)
        time.sleep(3)  # 證交所網站有頻率限制
        if closes:
            return d, closes
    raise RuntimeError(f"{day} 後一週都找不到交易資料")


def month_history(asof):
    """過去 12 個月、每月同一天附近的交易日與當天全市場收盤。"""
    dates, months = [], []
    for k in range(12, 0, -1):
        y, m = divmod(asof.month - 1 - k, 12)
        target = dt.date(asof.year + y, m + 1, min(asof.day, 28))
        d, closes = trading_day_near(target)
        dates.append(f"{d:%Y%m%d}")
        months.append(closes)
    return dates, months


def previous_history(prev, asof, err):
    """CR-017：月收盤抓不到時，沿用上一份 tw.json 的 12 個月月收盤（已還原）與近一年配息，只更新最新收盤。

    2026-11-30、12-01 證交所網站對 GitHub 主機回 502／拒絕連線，12 次月收盤裡只要一次失敗整支就失敗，
    最新收盤明明抓到了也跟著丟掉，網站股價停在 11/27。上一份太舊（超過 31 天）或格式不對時照舊失敗。
    回傳 (12 個月份日期, {代號: 上一份那一列})。
    """
    dates = prev.get("dates") or []
    old_asof = prev.get("asof", "")
    if len(dates) != 13 or not old_asof or (asof - dt.date.fromisoformat(old_asof)).days > 31:
        raise err
    print(f"warn  過去 12 個月月收盤抓取失敗（{err}），沿用上一份 {old_asof} 的月收盤與配息，只更新最新收盤", file=sys.stderr)
    return dates[:12], {s["c"]: s for s in prev.get("stocks", []) + prev.get("etfs", [])}


def update_closes(store, day, rows):
    """CR-033：把當天全市場收盤加進 {"dates": [YYYY-MM-DD...], "c": {代號: [收盤或 None，對齊 dates]}}，
    只留最近 MA_DAYS 天、而且在 MA_SPAN 個日曆天之內。

    同一天重跑會覆蓋那一天；比最後一天還舊的資料不加（不讓重跑舊資料打亂順序）。
    """
    dates, table = list(store.get("dates") or []), {k: list(v) for k, v in (store.get("c") or {}).items()}
    closes = {}
    for r in rows:
        code, p = r["Code"], num(r.get("ClosingPrice"))
        if p and (code.startswith("00") or (len(code) == 4 and code.isdigit())):
            closes[code] = p
    if day in dates:
        i = dates.index(day)
    elif dates and day < dates[-1]:
        return {"dates": dates, "c": table}
    else:
        dates.append(day)
        i = len(dates) - 1
        for v in table.values():
            v.append(None)
    for code, p in closes.items():
        table.setdefault(code, [None] * len(dates))[i] = p
    for code in table:
        if code not in closes:
            table[code][i] = None
    oldest = f"{dt.date.fromisoformat(dates[-1]) - dt.timedelta(days=MA_SPAN):%Y-%m-%d}"
    cut = max(len(dates) - MA_DAYS, sum(d < oldest for d in dates), 0)
    dates = dates[cut:]
    table = {k: v[cut:] for k, v in table.items() if any(x is not None for x in v[cut:])}
    return {"dates": dates, "c": table}


def moving_avg(store, code, evs=()):
    """最近 MA_DAYS 個交易日的收盤平均；有收盤的天數不到 MA_MIN_DAYS 回傳 None。evs 是面額變更與減資（CR-062）。"""
    days = [(d.replace("-", ""), v) for d, v in zip(store.get("dates") or [], (store.get("c") or {}).get(code, [])) if v is not None]
    vals = adjust([v for _, v in days], [d for d, _ in days], evs) if evs else [v for _, v in days]
    return round(sum(vals) / len(vals), 2) if len(vals) >= MA_MIN_DAYS else None


def main():
    rows, asof, from_site = latest_day_all()
    day_all = {r["Code"]: r for r in rows}
    avg = {r["Code"]: r for r in optional(lambda: get(f"{OPENAPI}/exchangeReport/STOCK_DAY_AVG_ALL"), [], "月均價")}
    bw = optional(lambda: site_bwibbu(asof), {}, "網站本益比") if from_site else {}
    bw = bw or {r["Code"]: r for r in get(f"{OPENAPI}/exchangeReport/BWIBBU_ALL")}
    ind = {r["公司代號"]: r["產業別"] for r in get(f"{OPENAPI}/opendata/t187ap03_L")}
    prev_data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    old_closes = json.loads(CLOSES.read_text(encoding="utf-8")) if CLOSES.exists() else {}
    closes = update_closes(old_closes, f"{asof:%Y-%m-%d}", rows)
    reused = None  # CR-017：沿用上一份月收盤時，{代號: 上一份那一列}
    try:
        dates, months = month_history(asof)
        dates.append(f"{asof:%Y%m%d}")
        events, cash = dividends(dates[0], dates[-1])
    except Exception as e:  # noqa: BLE001  證交所網站連不上（502、拒絕連線、回非 JSON）
        dates, reused = previous_history(prev_data, asof, e)
        dates.append(f"{asof:%Y%m%d}")
        months, events, cash = [], {}, {}
    # CR-062：面額變更與減資。端點連不上就用 data/price_events.json 已知的事件；沒查成功就不更新查詢日
    ledger = json.loads(EVENTS.read_text(encoding="utf-8")) if EVENTS.exists() else {"asof": None, "events": []}
    fresh = optional(lambda: price_events(dates[0], dates[-1]), None, "面額變更與減資")
    if fresh is not None:
        ledger = {**ledger, "asof": f"{asof:%Y-%m-%d}", "events": merge_events(ledger["events"], fresh)}
    splits = {}
    for e in ledger["events"]:
        if e["d"] <= dates[-1]:
            splits.setdefault(e["c"], []).append((e["d"], e["ref"] / e["pre"]))
    # 沿用上一份月收盤時，上一份的資料日以前都還原過了，只補之後的事件
    since = prev_data["asof"].replace("-", "") if reused is not None else dates[0]
    stocks, etfs = [], []
    for code, r in day_all.items():
        tv, p = num(r.get("TradeValue")), num(r.get("ClosingPrice"))
        is_etf = code.startswith("00")
        if not (tv and p and tv >= (MIN_TV_ETF if is_etf else MIN_TV)):
            continue
        if not is_etf and not (len(code) == 4 and code.isdigit()):
            continue
        if reused is not None:
            if code not in reused:
                continue  # 上一份沒有這檔（新上市或成交值剛過門檻），等月收盤抓得到再加入
            m = reused[code]["m"]
            cash[code] = reused[code].get("cd", 0)
            if not is_etf:
                m = adjust(m, dates[:12], [e for e in splits.get(code, []) if e[0] > since])
        else:
            m = [mc.get(code) for mc in months]
            if any(v is None for v in m):
                continue  # 上市未滿一年
            evs = events.get(code, []) + ([] if is_etf else splits.get(code, []))
            m = adjust(m, dates[:12], [e for e in evs if e[0] > since])
        seq = m + [p]
        if is_etf and any(not 0.45 < y / x < 2.2 for x, y in zip(seq, seq[1:])):
            continue  # ETF 期間內有分割或反分割，價格無法比較
        if not is_etf and impossible_jump(seq):
            print(f"warn  {code} {r['Name']} 的月收盤有不可能的跳動，查不到對應的面額變更或減資，這次不列入", file=sys.stderr)
            continue
        chg = num(r.get("Change")) or 0
        row = {
            "c": code, "n": r["Name"], "p": p,
            "chg": round(chg / (p - chg) * 100, 2) if p != chg else 0,
            "tv": round(tv / 1e8, 2),
            "ma": moving_avg(closes, code, [] if is_etf else splits.get(code, [])) or num(avg.get(code, {}).get("MonthlyAveragePrice")) or p,
            "m": m,
        }
        if is_etf:
            c = round(cash.get(code, 0), 3)
            row.update({"i": "ETF", "t": etf_type(code, r["Name"]), "pe": None, "pb": None,
                        "dy": round(c / p * 100, 2), "cd": c})
            etfs.append(row)
        else:
            b = bw.get(code, {})
            row.update({"i": ind.get(code, "20"), "pe": num(b.get("PEratio")),
                        "dy": num(b.get("DividendYield")), "pb": num(b.get("PBratio"))})
            stocks.append(row)
    stocks.sort(key=lambda s: -s["tv"])
    etfs.sort(key=lambda s: -s["tv"])
    # 證交所偶爾回空表或欄位改名；筆數不對或日期倒退就不覆蓋，網站繼續用上一份好資料
    prev = prev_data.get("asof", "")
    if len(stocks) < MIN_STOCKS or len(etfs) < MIN_ETFS:
        sys.exit(f"fail  筆數太少（個股 {len(stocks)}、ETF {len(etfs)}），保留舊檔 {prev}")
    if f"{asof:%Y-%m-%d}" < prev:
        sys.exit(f"fail  資料日 {asof} 比舊檔 {prev} 還舊，保留舊檔")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    ind_pe, mkt_pe = peer_pe(bw, ind)
    out = {"asof": f"{asof:%Y-%m-%d}", "dates": dates, "stocks": stocks, "etfs": etfs, "ind_pe": ind_pe, "mkt_pe": mkt_pe}
    if reused is not None:
        out["m_asof"] = prev_data.get("m_asof") or prev  # 月收盤實際是哪一份資料算的
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    CLOSES.write_text(json.dumps(closes, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if fresh is not None:
        EVENTS.write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
    used = [f"{s['c']} {s['n']}" for s in stocks if any(d > dates[0] for d, _ in splits.get(s["c"], []))]
    print(f"note  近一年有面額變更或減資、已還原：{'、'.join(used) or '無'}")
    print(f"ok  個股 {len(stocks)} 檔、ETF {len(etfs)} 檔，資料日 {asof}")


if __name__ == "__main__":
    main()
