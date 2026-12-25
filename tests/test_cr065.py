"""CR-065 全站檢查後的錯誤修正。每一項都對應一個曾經出現在網站上的錯誤"""
import datetime as dt
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import build_site
import fetch_dividends
import fetch_twse
import site_pages
import weekly_notes

ROOT = Path(__file__).resolve().parent.parent
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="需要 Node")


def read(p):
    return (ROOT / p).read_text(encoding="utf-8")


def node(code):
    r = subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def cut(path, a, b):
    t = read(path)
    return t[t.index(a):t.index(b)]


# ---------- 1 互相監測：掉出名單的股票也要有後續收盤價 ----------
@needs_node
def test_monitor_keeps_prices_of_earlier_pool_stocks():
    out = node("""import {fillPrices,evaluate} from "./scripts/monitor_ledger.mjs";
      const K=["a"],mk=(d,px,s)=>({d,keys:K,px,s,f:[],audit:{}});
      const days=[mk("2026-01-01",{X:100},{X:[1]}),mk("2026-01-08",{Y:5},{Y:[1]}),mk("2026-03-30",{Z:5},{Z:[1]})];
      const price=c=>({X:90,Y:5})[c];
      fillPrices(days,1,price);fillPrices(days,2,price);
      const e=evaluate(days,K).scores;
      console.log(JSON.stringify([days[1].px,days[1].s,days[2].px,e.bench.w.bull,e.advisors.a.w]))""")
    assert out[0] == {"Y": 5, "X": 90} and out[1] == {"Y": [1]}   # 只補價格，不補看法
    assert out[2] == {"Z": 5}                                     # 超過一個月對帳期的就不用再記
    assert out[3] == [-10, 1] and out[4] == [0, 1]


def test_committed_monitor_has_no_dropped_observations():
    days = json.loads(read("data/monitor.json"))["days"]
    # 這 4 天保存的全部上市櫃清單不是當天的，補不了價格
    no_full_list = {"2026-10-29", "2026-11-02", "2026-11-03", "2026-12-01"}
    halted = {"6108"}   # 競國 12/11、12/15 沒有成交，沒有收盤價可補
    miss = total = 0
    for i, day in enumerate(days):
        for h in (7, 28):
            target = (dt.date.fromisoformat(day["d"]) + dt.timedelta(days=h)).isoformat()
            later = next((x for x in days[i + 1:] if x["d"] >= target), None)
            if not later or later["d"] in no_full_list:
                continue
            total += len(day["s"])
            miss += sum(c not in later["px"] for c in day["s"] if c not in halted)
    assert total > 500 and miss == 0


# ---------- 2 殖利率要和收盤價同一天 ----------
def test_listed_yield_comes_from_the_price_day():
    site = {"2330": {"PEratio": "30.1", "DividendYield": "1.2", "PBratio": "9"}}
    old = [{"Code": "2330", "Name": "台積電", "PEratio": "29", "DividendYield": "1.3", "PBratio": "8"}]
    got = fetch_dividends.listed_ratios("2026-12-24", {"2330": "台積電"}, site=lambda d: site if d == dt.date(2026, 12, 24) else {},
                                        openapi=lambda: old)
    assert got[0]["DividendYield"] == "1.2" and got[0]["Name"] == "台積電" and got[0]["Code"] == "2330"

    def down(_):
        raise OSError("連不上")
    assert fetch_dividends.listed_ratios("2026-12-24", {}, site=down, openapi=lambda: old) == old


# ---------- 3 除權息頁的今天 ----------
@needs_node
def test_dividend_page_separates_today_from_price_day():
    code = cut("web/dividend.template.html", "// CR-065 日期", "// CR-065 日期結束")
    out = node(code + """;const t=new Date("2026-12-27T17:00:00Z");
      console.log(JSON.stringify([taipeiDay(t),exState("2026-12-28","2026-12-24"),exState("2026-12-24","2026-12-24"),exState("2026-12-23","2026-12-24")]))""")
    assert out == ["2026-12-28", "future", "today", "past"]
    assert "const TODAY=D.asof" not in read("web/dividend.template.html")


# ---------- 4 模擬倉：持股掉出名單 ----------
@needs_node
def test_sim_quote_survives_stock_leaving_the_list():
    code = cut("web/sim.template.html", "// CR-065 查價", "// CR-065 查價結束")
    out = node("""const TW={asof:"2026-12-24"},ALL2=[{c:"2330",n:"台積電",p:1000,i:"24"}];let S={pos:{"2491":{sh:10,cost:30},"9999":{sh:1,cost:7,px:8}}};
      const byCode=c=>ALL2.find(s=>s.c===c);""" + code + """
      const before=quote("2491");useFullList({asof:"2026-12-24",stock:[["2491","吉祥全","上市","光電業",25.1,-0.7,0.05]],etf:[["00X","債","上市","債券",10,0,0]]});
      console.log(JSON.stringify([quote("2330").p,before.p,before.old,quote("2491").p,quote("2491").old??null,quote("9999").p,quote("9999").old,quote("00X").i]))""")
    assert out == [1000, 30, True, 25.1, None, 8, True, "ETF"]
    body = read("web/sim.template.html")
    assert "mv+=byCode(c).p" not in body


def test_sim_backtest_notes_do_not_claim_a_bull_market():
    t = read("web/sim.template.html")
    assert "這半年台股是多頭" not in t and "最大的 325 檔" not in t


# ---------- 5 週考前五名 ----------
@needs_node
def test_exam_picks_match_homepage_order_and_cap():
    picks, tops, etf = node("""import {readFileSync} from "node:fs";import {runExam} from "./scripts/weekly_exam.mjs";import {makeContext} from "./scripts/advisor_desk.mjs";
      const tw=JSON.parse(readFileSync("data/tw.json","utf8")),r=runExam({week:"2026-W52",tw}),c=makeContext(tw);
      const stock=new Set(tw.stocks.map(s=>s.c));
      const only={...tw,etfs:[]},r2=runExam({week:"2026-W52",tw:only});
      console.log(JSON.stringify([Object.fromEntries(c.keys.map(k=>[k,r2.advisors[k].picks.slice(0,3).map(x=>x.c)])),Object.fromEntries(c.keys.map(k=>[k,c.top(k)])),
        c.keys.flatMap(k=>r.advisors[k].picks.map(x=>(tw.etfs.find(e=>e.c===x.c)||{}).t))]))""")
    assert picks == tops
    assert not {"槓桿反向", "期貨商品"} & set(etf)


@needs_node
def test_exam_median_averages_the_middle_two():
    assert node('import {median} from "./scripts/weekly_exam.mjs";console.log(JSON.stringify([median([1,2,3,10]),median([3,1,2]),median([])]))') == [2.5, 2, 0]


# ---------- 6 ETF 分類 ----------
@pytest.mark.parametrize("code,name,want", [
    ("00918", "大華優利高填息30", "高股息"), ("00757", "統一FANG+", "海外"), ("00737", "國泰AI機器人", "海外"),
    ("00643", "群益深証中小", "海外"), ("00875", "國泰網路資安", "海外"), ("00712", "復華富時不動產", "海外"),
    ("0050", "元大台灣50", "市值型"), ("00891", "中信關鍵半導體", "主題型"), ("00927", "群益半導體收益", "高股息"),
    ("00646", "元大S&P500", "海外"), ("0052", "富邦科技", "主題型")])
def test_etf_type(code, name, want):
    assert fetch_twse.etf_type(code, name) == want


# ---------- 7 ETF 持股名稱結尾的 * ----------
def test_holdings_match_names_with_star():
    assert site_pages.plain_name("國巨*") == site_pages.plain_name("國巨") == "國巨"
    uni = json.loads(read("data/universe.json"))
    hold = json.loads(read("data/etf_holdings.json"))["etfs"]
    want = sum(any(n.rstrip("*") == "國巨" for n, _ in h.get("h", [])) for h in hold.values())
    code = next(r[0] for r in uni["stock"] if r[1].rstrip("*") == "國巨")
    page = site_pages.stock_pages()[f"s/{code}.html"][4]
    assert want > 10 and f"哪些 ETF 持有它（{want} 檔）" in page
    assert "OWN[x.name]" not in read("web/market.template.html")


# ---------- 8 存款利率 ----------
@needs_node
def test_rates_hide_expired_promos_and_flag_fallback():
    code = cut("web/rates.template.html", "// CR-065 專案期限", "// CR-065 專案期限結束")
    out = node(code + """;console.log(JSON.stringify([livePromos([{until:"2026-10-31"},{until:"2026-12-25"},{until:"2027-03-31"}],"2026-12-25").length,
      swapped({ts:{"12":[1.42,null]}},"ts","12","1"),swapped({ts:{"12":[1.42,1.4]}},"ts","12","1"),swapped({d:{}},"活儲","12","1")]))""")
    assert out == [2, True, False, False]


# ---------- 9、10、11 ----------
def test_weekly_notes_show_exam_score(tmp_path, monkeypatch):
    (tmp_path / "data/archive").mkdir(parents=True)
    (tmp_path / "data/exam").mkdir()
    desk = {"asof": "2026-12-14", "journals": {"tech": {"name": "陳怡君", "top": ["1"], "lines": {}}}, "talks": []}
    (tmp_path / "data/archive/2026-12-14.json").write_text(json.dumps({"asof": "2026-12-14", "desk": desk}), encoding="utf-8")
    (tmp_path / "data/exam/index.json").write_text(json.dumps({"weeks": [{"week": "2026-W51"}]}), encoding="utf-8")
    (tmp_path / "data/exam/2026-W51.json").write_text(json.dumps({"advisors": {"tech": {"pro_score": 88}}}), encoding="utf-8")
    monkeypatch.setattr(weekly_notes, "ROOT", tmp_path)
    assert "週考 88 分" in weekly_notes.sentence(weekly_notes.weeks()[0]["adv"]["tech"])


def test_calendar_has_2027_central_bank_meetings():
    ev = json.loads(read("knowledge/calendar.zh.json"))["events"]
    days = [e["date"] for e in ev if "央行理監事會" in e["title"] and e["date"] > "2027"]
    assert days == ["2027-03-18", "2027-06-17", "2027-09-23", "2027-12-16"]


def test_wording_matches_label_boundaries():
    """LABEL：s <= -0.5 就是不看好，所以剛好 −0.5 分也算"""
    t = {x["k"]: x["d"] for x in json.loads(read("knowledge/basics.zh.json"))["terms"]}
    home = read("web/index.template.html")
    assert "分數低於 −0.5" not in t["不看好"] + home and "−0.5 以下" in t["不看好"]
    assert "剛好" not in t["不好不壞"] and "高於 −0.5" in t["不好不壞"]
    assert "一位固定的審查者" not in t["互評"] and "兩位" in t["互評"]
    assert not re.search("殖利率|本益比", build_site.META["market.html"][1])
