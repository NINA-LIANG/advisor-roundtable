"""發佈前的資料品質關卡：資料壞掉就擋下來，網站繼續顯示上一份好資料。

用法：python scripts/validate_data.py [--status data/status.json]
  - 有「錯誤」（格式壞、筆數太少、價格不合理、知識庫欄位缺漏）→ 結束碼 1，每日更新不會提交也不會發佈
  - 只有「警告」（資料太舊、某支抓取程式失敗而沿用舊檔）→ 照常發佈，另外開 Issue 通知
  - 單檔股價異常（漲跌超過限制、疑似分割沒還原）只警告；異常超過 2% 代表整份資料有問題，算錯誤（CR-059）
  - --status 會寫出各份資料的日期、筆數、狀態，build_site.py 用它產生「資料狀態」頁
  - 在 GitHub Actions 裡，環境變數 STEPS 帶入 ${{ toJSON(steps) }}，用來記錄每支抓取程式的成敗
"""

import datetime as dt
import json
import math
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPE = dt.timezone(dt.timedelta(hours=8))
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 每份資料：檔名、名稱、用在哪一頁、超過幾天算太舊、由哪一個 Actions 步驟（id）產生
DATASETS = [
    ("tw", "tw.json", "上市股票與 ETF 收盤", "理專圓桌、模擬倉、考場", 5, "twse"),
    ("universe", "universe.json", "上市櫃全部股票與 ETF", "台股全覽", 5, "universe"),
    ("dividends", "dividends.json", "除權息與殖利率", "除權息行事曆", 5, "dividends"),
    ("rates", "rates.json", "銀行牌告利率", "存款利率", 7, "rates"),
    ("etf_holdings", "etf_holdings.json", "ETF 持股明細", "台股全覽", 10, "holdings"),
    ("financials", "financials.json", "上市櫃財報與月營收", "台股全覽", 10, "financials"),
    ("popular", "popular.json", "人氣小報（定期定額排行每月自動）", "人氣小報", 45, "popular"),
]
ADVISORS = ("tech", "macro", "value", "mom", "quant", "div")
ADVISOR_FIELDS = {"career": list, "risk": list, "criteria": list, "fields": list, "db": list, "blind": str, "client": str}


# CR-059 每檔必填欄位；少一個欄位，理專就會默默改用別的條件判斷
TW_FIELDS = ("c", "n", "i", "p", "chg", "tv", "ma", "m", "dy")
STOCK_FIELDS, ETF_FIELDS = ("pe", "pb"), ("t", "cd")
MKT_PE_RANGE = (5, 60)       # 2026-11 至 12 月的快照落在 14.3～15.6
MAX_OUTLIER_SHARE = 0.02     # 異常超過 2% 就不是個別公司的事，是整份資料抓錯
THRESHOLDS = json.loads((ROOT / "knowledge" / "governance" / "contracts.json").read_text(encoding="utf-8"))["thresholds"]
EVENTS_MAX_AGE = 14  # 天；農曆年封關約 10 天


def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def pos(x):
    return num(x) and x > 0


def check_row(s, etf):
    """一檔的欄位是否齊全、型別與範圍對不對"""
    c = s.get("c", "?")
    miss = [k for k in TW_FIELDS + (ETF_FIELDS if etf else STOCK_FIELDS) if k not in s]
    if miss:
        return [f"{c} 缺少欄位 {'、'.join(miss)}"]
    err = [f"{c} 的 {k} 不合理：{s[k]!r}" for k in ("tv", "ma") if not pos(s[k])]
    if not num(s["chg"]):
        err.append(f"{c} 的 chg 不合理：{s['chg']!r}")
    # 虧損的公司沒有本益比、沒公布配息的沒有殖利率，用 null 表示；其他情況要是合理的數字
    err += [f"{c} 的 {k} 不合理：{s[k]!r}" for k in (() if etf else STOCK_FIELDS) if s[k] is not None and not pos(s[k])]
    err += [f"{c} 的 {k} 不合理：{s[k]!r}" for k in (("dy", "cd") if etf else ("dy",)) if s[k] is not None and not (num(s[k]) and s[k] >= 0)]
    if not isinstance(s["i"], str) or not s["i"] or (etf and not s["t"]):
        err.append(f"{c} 沒有產業別或類型")
    return err


def row_outliers(s, etf):
    """數字格式正確但不尋常；股票每日漲跌幅限制是 10%，槓桿 ETF 較寬"""
    out, lim = [], 30 if etf else 10.5
    if abs(s["chg"]) > lim:
        out.append(f"當日漲跌 {s['chg']}% 超過 {lim}%")
    if not 0.4 <= s["p"] / s["ma"] <= 2.5:
        out.append(f"收盤價 {s['p']} 和月均價 {s['ma']} 差太多")
    seq = [*s["m"], s["p"]]
    if any(not THRESHOLDS["month_down"] <= b / a <= THRESHOLDS["month_up"] for a, b in zip(seq, seq[1:])):
        out.append("月收盤有一個月內不可能的跳動，疑似面額變更、分割或減資沒有還原，技術、動能、量化三派的分數不可採信")
    return out


def events_warning(ledger, today):
    """CR-062：面額變更與減資多久沒向證交所查成功；查不到的期間新發生的事件不會還原"""
    asof = ledger.get("asof")
    if asof and (today - dt.date.fromisoformat(asof)).days <= EVENTS_MAX_AGE:
        return []
    return [f"面額變更與減資{f'從 {asof} 起' if asof else '還'}沒有向證交所查成功，只用已知的事件還原"]


def tw_outliers(d):
    """單檔異常：不擋發佈，寫進警告（每檔一句）"""
    return [f"{s['c']} {s['n']} {'；'.join(o)}" for k in ("stocks", "etfs") for s in d.get(k, [])
            if (o := row_outliers(s, k == "etfs"))]


def check_medians(d):
    """同業中位數缺漏時，網頁會改用「只有熱門股」的中位數，價值派分數就變了"""
    ind, mkt = d.get("ind_pe"), d.get("mkt_pe")
    if not isinstance(ind, dict) or not ind:
        return ["缺少同業本益比中位數 ind_pe"]
    err = [] if num(mkt) and MKT_PE_RANGE[0] <= mkt <= MKT_PE_RANGE[1] else [f"全市場本益比中位數 mkt_pe 不合理：{mkt!r}"]
    err += [f"產業 {i} 的本益比中位數不合理：{v!r}" for i, v in ind.items()
            if not (isinstance(v, dict) and pos(v.get("med")) and isinstance(v.get("n"), int) and v["n"] > 0)]
    # 91 是存託憑證，不算在上市普通股的中位數裡；規則會改用全市場中位數
    need = {s["i"] for s in d["stocks"] if pos(s.get("pe"))} - {"91"}
    return err + [f"產業 {i} 有股票但沒有本益比中位數" for i in sorted(need - set(ind))]


def check_dates(d):
    ds = d.get("dates", [])
    if len(ds) != 13:
        return ["dates 應該有 13 個日期"]
    if sorted(set(ds)) != ds:
        return ["dates 沒有依日期排序或有重複"]
    return [] if ds[-1] == str(d.get("asof", "")).replace("-", "") else [f"dates 最後一天 {ds[-1]} 和資料日 {d.get('asof')} 不同"]


def check_tw(d):
    err = []
    stocks, etfs = d.get("stocks", []), d.get("etfs", [])
    if len(stocks) < 200:
        err.append(f"個股只有 {len(stocks)} 檔（平常約 320 檔）")
    if len(etfs) < 20:
        err.append(f"ETF 只有 {len(etfs)} 檔（平常約 80 檔）")
    err += check_dates(d)
    for s in stocks + etfs:
        c = s.get("c", "?")
        if not pos(s.get("p")):
            err.append(f"{c} 收盤價不合理：{s.get('p')}")
        m = s.get("m") or []
        if len(m) != 12 or not all(pos(v) for v in m):
            err.append(f"{c} 月收盤不是 12 個正數")
        if not s.get("n"):
            err.append(f"{c} 沒有名稱")
    for s in stocks:
        if not re.fullmatch(r"\d{4}", str(s.get("c", ""))):
            err.append(f"個股代號格式不對：{s.get('c')}")
    codes = [s.get("c") for s in stocks + etfs]
    err += [f"代號重複：{c}" for c in sorted({str(c) for c in codes if codes.count(c) > 1})]
    err += [e for s in stocks for e in check_row(s, False)] + [e for s in etfs for e in check_row(s, True)]
    if not err:
        err += check_medians(d)
        odd = len(tw_outliers(d))
        if odd > MAX_OUTLIER_SHARE * len(codes):
            err.append(f"{odd} 檔股價異常，超過全部的 {MAX_OUTLIER_SHARE:.0%}，可能整份抓錯")
    return len(stocks) + len(etfs), err[:20]


def check_universe(d):
    err = []
    for k, need in (("stock", 1500), ("etf", 150)):
        rows = d.get(k, [])
        if len(rows) < need:
            err.append(f"{k} 只有 {len(rows)} 筆（至少要 {need}）")
        priced = sum(1 for r in rows if len(r) > 4 and pos(r[4]))
        if rows and priced / len(rows) < 0.9:
            err.append(f"{k} 有收盤價的只有 {priced}/{len(rows)}")
    return len(d.get("stock", [])) + len(d.get("etf", [])), err


def check_dividends(d):
    err = [f"缺少 {k}" for k in ("up", "past", "yld", "etf") if not isinstance(d.get(k), list)]
    if not err and len(d["yld"]) < 1000:
        err.append(f"殖利率只有 {len(d['yld'])} 檔（平常約 1700 檔）")
    return sum(len(d.get(k) or []) for k in ("up", "past", "yld")), err


def check_rates(d):
    banks = d.get("banks", [])
    err = [] if len(banks) >= 10 else [f"銀行只有 {len(banks)} 家"]
    err += [f"第 {i + 1} 家銀行沒有名稱" for i, b in enumerate(banks) if not b.get("n")]
    return len(banks), err


def check_holdings(d):
    n = len(d.get("etfs", {}))
    return n, [] if n >= 20 else [f"ETF 持股只有 {n} 檔"]


def check_financials(d):
    if d.get("pending"):  # 剛加進來、Actions 還沒第一次抓
        return 0, []
    fin, cols = d.get("fin", {}), d.get("cols", [])
    err = [] if len(fin) >= 800 else [f"財報只有 {len(fin)} 家（上市櫃平常約 1800 家）"]
    err += [f"{c} 財報欄位數不對" for c, r in list(fin.items()) if len(r) != len(cols)][:5]
    if not re.fullmatch(r"\d{4} Q[1-4]", d.get("quarter", "")):
        err.append(f"季別格式不對：{d.get('quarter')!r}")
    return len(fin), err


def check_popular(d):
    err = [] if d.get("dca_etf") and d.get("dca_stock") else ["定期定額排行是空的"]
    return len(d.get("dca_etf", [])), err


CHECKS = {"tw": check_tw, "universe": check_universe, "dividends": check_dividends, "rates": check_rates,
          "etf_holdings": check_holdings, "financials": check_financials, "popular": check_popular}


def check_knowledge(root):
    """知識庫是人工編輯的，最容易打錯字；欄位缺了網頁會整塊空白"""
    err = []
    docs = {}
    for p in sorted((root / "knowledge").glob("*.json")):
        try:
            docs[p.name] = json.loads(p.read_text(encoding="utf-8"))
        except ValueError as e:
            err.append(f"knowledge/{p.name} 不是合法 JSON：{e}")
    adv = docs.get("advisors.zh.json")
    if adv is not None:
        for k in ADVISORS:
            a = adv.get(k)
            if not isinstance(a, dict):
                err.append(f"advisors.zh.json 少了理專 {k}")
                continue
            for f, typ in ADVISOR_FIELDS.items():
                if not isinstance(a.get(f), typ) or not a.get(f):
                    err.append(f"advisors.zh.json 的 {k}.{f} 缺少或格式不對（應為{'清單' if typ is list else '文字'}）")
    basics = docs.get("basics.zh.json")
    if basics is not None:
        for i, t in enumerate(basics.get("terms", [])):
            if not all(t.get(x) for x in ("g", "k", "d")):
                err.append(f"basics.zh.json 第 {i + 1} 個名詞缺少 g／k／d")
    insider = docs.get("insider.zh.json")
    if insider is not None:
        for i, s in enumerate(insider.get("sections", [])):
            if not all(s.get(x) for x in ("id", "title", "items")):
                err.append(f"insider.zh.json 第 {i + 1} 個分區缺少 id／title／items")
    return err


def check_crosscheck(root, tw_asof):
    """理專憲章第一條「有據」：crosscheck_twse.py 比對同一個資料日的結果有不符就是錯誤（不發佈）"""
    path = root / "data" / "crosscheck.json"
    if not path.exists():
        return [], "還沒有比對紀錄"
    c = json.loads(path.read_text(encoding="utf-8"))
    if c.get("asof") != tw_asof:
        return [], f"比對紀錄是 {c.get('asof')} 的，不是目前資料日 {tw_asof}"
    if c.get("skipped"):
        return [], f"{tw_asof} 沒有比對（{c['skipped']}）"
    bad = c.get("mismatches", [])
    if bad:
        x = bad[0]
        return [f"crosscheck.json：{len(bad)} 項和證交所 {tw_asof} 的公告不符，例如 {x['c']} {x['n']} {x['field']} 網站 {x['site']}、證交所 {x['twse']}"], ""
    return [], f"{c.get('checked', 0)} 檔和證交所 {tw_asof} 的公告一致"


def tw_staleness(asof, today):
    """CR-027：股價用「漏掉幾個交易日」判斷過期，不只看日曆天。
    數 asof 之後、今天之前的星期一到五（今天的收盤可能還沒公布，不算）；漏 2 天以上就警告。
    沒有讀休市表（避免多一次網路請求），所以連假會多警告，訊息裡註明。"""
    try:
        d = dt.date.fromisoformat(asof) + dt.timedelta(days=1)
    except ValueError:
        return ""
    n = 0
    while d < today:
        n += d.weekday() < 5
        d += dt.timedelta(days=1)
    return f"已經漏掉 {n} 個交易日的收盤（{asof} 之後；遇到連假屬正常）" if n >= 2 else ""


def validate(root=ROOT, today=None, steps=None):
    """回傳 (錯誤清單, 警告清單, 狀態)"""
    today = today or dt.datetime.now(TPE).date()
    steps = steps or {}
    errors, warnings, rows = [], [], []
    for key, fname, name, page, max_age, step in DATASETS:
        row = {"key": key, "file": f"data/{fname}", "name": name, "page": page, "asof": "", "count": 0,
               "age": None, "state": "ok", "note": "", "step": steps.get(step, {}).get("outcome", "") if step else ""}
        try:
            d = json.loads((root / "data" / fname).read_text(encoding="utf-8"))
            asof = str(d.get("asof") or d.get("issue") or "")
            if not DATE.match(asof):
                raise ValueError(f"資料日期格式不對：{asof!r}")
            row["asof"] = asof
            row["count"], bad = CHECKS[key](d)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            bad = [str(e)]
        if bad:
            row["state"], row["note"] = "error", "；".join(bad[:3])
            errors += [f"{fname}：{b}" for b in bad]
        else:
            row["age"] = (today - dt.date.fromisoformat(row["asof"])).days
            notes = []
            if row["age"] > max_age:
                notes.append(f"已經 {row['age']} 天沒更新（超過 {max_age} 天；連假期間屬正常）")
            elif key == "tw" and tw_staleness(row["asof"], today):
                notes.append(tw_staleness(row["asof"], today))
            if key == "tw":
                notes += tw_outliers(d)
                ev = root / "data" / "price_events.json"
                notes += events_warning(json.loads(ev.read_text(encoding="utf-8")) if ev.exists() else {}, today)
            if row["step"] == "failure":
                notes.append("今天抓取失敗，沿用上一份資料")
            if d.get("m_asof"):  # CR-017
                notes.append(f"證交所月收盤抓不到，近一年走勢沿用 {d['m_asof']} 的資料（最新收盤已更新）")
            if notes:
                row["state"], row["note"] = "warn", "；".join(notes)
                warnings += [f"{fname}：{n}" for n in notes]
        rows.append(row)
    kb = check_knowledge(root)
    errors += kb
    tw_asof = next((r["asof"] for r in rows if r["key"] == "tw"), "")
    cc_err, cc_note = check_crosscheck(root, tw_asof) if tw_asof else ([], "")
    errors += cc_err
    status = {
        "checked": dt.datetime.now(TPE).strftime("%Y-%m-%d %H:%M"),
        "ok": not errors, "datasets": rows, "knowledge": kb or ["全部通過"],
        "crosscheck": cc_err[0] if cc_err else cc_note,
        "errors": errors, "warnings": warnings,
        "steps": {k: v.get("outcome", "") for k, v in steps.items()},
        "run": (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
                if os.environ.get("GITHUB_RUN_ID") else ""),
    }
    return errors, warnings, status


def main():
    try:
        steps = json.loads(os.environ.get("STEPS") or "{}")
    except ValueError:
        steps = {}
    errors, warnings, status = validate(steps=steps)
    if "--status" in sys.argv:
        out = Path(sys.argv[sys.argv.index("--status") + 1])
        out.write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in status["datasets"]:
        mark = {"ok": "ok  ", "warn": "warn", "error": "FAIL"}[r["state"]]
        print(f"{mark} {r['file']:<24} {r['asof'] or '-':<10} {r['count']:>5} 筆  {r['note']}")
    if status.get("crosscheck"):
        print(f"證交所比對：{status['crosscheck']}")
    for w in warnings:
        print(f"::warning::{w}")
    for e in errors:
        print(f"::error::{e}")
    if errors:
        sys.exit(f"資料品質檢查沒過（{len(errors)} 項錯誤），這次不發佈")
    print("資料品質檢查通過")


if __name__ == "__main__":
    main()
