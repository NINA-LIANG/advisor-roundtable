"""CR-023 人氣小報自動出刊：每月更新 data/popular.json 的定期定額排行。

資料來源：證交所「定期定額交易戶數統計排行月報表」
  網頁 https://www.twse.com.tw/zh/products/broker/month-rank.html
  API  https://www.twse.com.tw/rwd/zh/brokerService/ETFRank?response=json （免金鑰，每月第 7 個營業日公告上月資料）
回應每列是「名次、股票代號、名稱、戶數、ETF 代號、名稱、戶數」，前 20 名。

只改定期定額兩張排行（dca_etf、dca_stock）、dca_month 與出刊日 issue；
ETF 受益人數、市場溫度、財富報告、境外基金沒有免費 API，維持人工整理，頁面上各自標明資料月份。
類型（市值型、高股息…）與產業（金融、半導體…）沿用上一期的分類，新上榜的依 universe.json 判斷。
同一個月份已經出刊就不重寫；抓不到時保留舊資料、回傳非 0，由每日更新的品質檢查標示。
"""

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "popular.json"
API = "https://www.twse.com.tw/rwd/zh/brokerService/ETFRank?response=json"
SRC = ("證交所 定期定額交易戶數統計排行月報表", "https://www.twse.com.tw/zh/products/broker/month-rank.html")
TPE = timezone(timedelta(hours=8))
# 台股「市值型」：追蹤大盤或大型權值股的指數 ETF（universe.json 把它和主題型都歸在「指數／主題」）
CAP = re.compile(r"台灣50|台50|臺灣50|TOP50|領袖50|公司治理|ESG|中型100|市值|台灣加權|MSCI台灣")
STOCK_IND = {"金融保險業": "金融", "半導體業": "半導體", "通信網路業": "電信", "航運業": "航運",
             "電子零組件業": "電子", "其他電子業": "電子", "電腦及週邊設備業": "電子", "光電業": "電子",
             "電子通路業": "電子", "資訊服務業": "電子"}
ETF_KIND = {"高股息": "高股息", "主動式": "主動式", "海外股票": "海外", "槓桿反向": "槓桿反向", "債券": "債券", "商品期貨": "商品"}


def etf_type(code, name, prev, uni):
    if code in prev:
        return prev[code]
    kind = uni.get(code, "")
    if kind in ETF_KIND:
        return ETF_KIND[kind]
    return "市值型" if CAP.search(name) else "主題型"


def stock_ind(code, prev, uni):
    if code in prev:
        return prev[code]
    ind = uni.get(code, "")
    return STOCK_IND.get(ind, ind.removesuffix("業") or "其他")


def build(raw, old, universe, today):
    """raw：證交所 ETFRank 回應；old：上一期 popular.json；回傳新的 popular.json（月份沒變就回傳 None）"""
    if raw.get("stat") != "OK" or not raw.get("data"):
        raise ValueError(f"證交所回應不是 OK：{raw.get('stat')!r}")
    d = raw["date"]
    if not re.fullmatch(r"\d{8}", d):
        raise ValueError(f"日期格式不對：{d!r}")
    month = f"{d[:4]}-{d[4:6]}"
    if month <= old.get("dca_month", ""):
        return None
    n = lambda s: int(str(s).replace(",", ""))
    prev_e = {r[0]: r[3] for r in old.get("dca_etf", [])}
    prev_s = {r[0]: r[3] for r in old.get("dca_stock", [])}
    uni_e = {r[0]: r[3] for r in universe["etf"]}
    uni_s = {r[0]: r[3] for r in universe["stock"]}
    stock = [[r[1], r[2], n(r[3]), stock_ind(r[1], prev_s, uni_s)] for r in raw["data"] if r[1]]
    etf = [[r[4], r[5], n(r[6]), etf_type(r[4], r[5], prev_e, uni_e)] for r in raw["data"] if r[4]]
    if len(stock) < 10 or len(etf) < 10:
        raise ValueError(f"排行筆數太少：個股 {len(stock)}、ETF {len(etf)}")
    out = dict(old)
    out.update(issue=today, dca_month=month, dca_etf=etf, dca_stock=stock,
               dca_prev={"month": old.get("dca_month", ""), "etf": {r[0]: r[2] for r in old.get("dca_etf", [])},
                         "stock": {r[0]: r[2] for r in old.get("dca_stock", [])}})
    srcs = [s for s in old.get("sources", []) if s[1] != SRC[1]]
    out["sources"] = [list(SRC)] + srcs
    return out


def dump(d):
    """和人工整理時同一種排版：一個欄位一行"""
    rows = (f" {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False, separators=(',', ':'))}" for k, v in d.items())
    return "{\n" + ",\n".join(rows) + "\n}\n"


def main():
    from net import fetch
    old = json.loads(OUT.read_text(encoding="utf-8"))
    uni = json.loads((ROOT / "data" / "universe.json").read_text(encoding="utf-8"))
    try:
        raw = json.loads(fetch(API, headers={"Accept": "application/json"}))
        new = build(raw, old, uni, datetime.now(TPE).strftime("%Y-%m-%d"))
    except Exception as e:  # noqa: BLE001 — 任何錯誤都保留舊資料
        print(f"warn 人氣小報沒有更新，沿用 {old.get('dca_month')}：{e}", file=sys.stderr)
        return 1
    if new is None:
        print(f"ok  人氣小報 {old.get('dca_month')} 已是最新一期")
        return 0
    OUT.write_text(dump(new), encoding="utf-8")
    print(f"ok  人氣小報出刊：{new['dca_month']} 定期定額排行（{new['issue']}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
