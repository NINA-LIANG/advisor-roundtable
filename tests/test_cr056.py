"""CR-056 六人帳戶的市值：持股當天沒進「成交值超過 1 億」名單時，要用全部上市櫃收盤價，不能拿買進成本當市價"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="需要 Node")
BOOKS = json.loads((ROOT / "data/advisor_books.json").read_text(encoding="utf-8"))


def node(js):
    code = ('Promise.all([import("./scripts/advisor_desk.mjs"),import("node:fs")]).then(([m,fs])=>'
            f'console.log(JSON.stringify({js})))')
    r = subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


# 真的 makeContext：X 是持股，只在全部上市櫃清單裡（當天成交值不到 1 億）
CTX = """const tw=JSON.parse(fs.readFileSync("data/tw.json","utf8")),
  uni=(asof,p)=>({asof,stock:[["X","冷門股","上市","其他",p,0,0.1,"2000",10]],etf:[["00X","冷門基金","上市","股票型",p,0,0.1]]});"""


def test_price_falls_back_to_full_list_of_the_same_day_only():
    out = node("(()=>{" + CTX + """
      const a=m.makeContext(tw,undefined,uni(tw.asof,87.8)),b=m.makeContext(tw,undefined,uni("2000-01-01",87.8)),t=tw.stocks[0];
      return [a.price("X"),a.stockName("X"),a.isEtf("X"),a.isEtf("00X"),a.price(t.c)===t.p,b.price("X")??null]})()""")
    assert out == [87.8, "冷門股", False, True, True, None]   # 清單日期不同就不能用


def test_nav_uses_market_price_then_last_known_price_never_silently_cost():
    out = node("(()=>{" + CTX + """
      const pos=()=>({cash:1000,pos:{X:{sh:10,cost:157.72,since:"2026-11-05",n:"冷門股"}},pending:null,week:null});
      const seen=pos();seen.pos.X.px=90;
      return [m.navOf(pos(),m.makeContext(tw,undefined,uni(tw.asof,87.8))),m.navOf(seen,m.makeContext(tw))]})()""")
    assert out == [1878, 1900]


def test_step_remembers_price_and_can_sell_thinly_traded_stock():
    out = node("""(()=>{
      const ctx=(p,listed)=>({keys:["tech"],price:c=>p,listed:c=>listed?p:undefined,isEtf:()=>false,stockName:c=>c,
        top:()=>[],opinion:()=>({s:-1,why:["理由"]})});
      const mk=corrected=>({start:"2026-12-21",asof:"2026-12-21",corrected,prev:{},nav:{tech:[["2026-12-21",1]]},trades:{tech:[]},ref:[],
        state:{tech:{cash:0,week:"2026-12-21",pending:{sell:["X"],why:{},decided:"2026-12-21",kind:"sell"},pos:{X:{sh:100,cost:50,since:"2026-11-05",n:"X"}}}}});
      const a=m.stepBooks(mk({to:"2026-12-21"}),"2026-12-22",ctx(20,false)).books;
      const b=m.stepBooks(mk({to:"2026-12-22"}),"2026-12-22",ctx(20,false)).books;
      return [a.trades.tech.length,a.trades.tech[0]?.p,b.trades.tech.length,b.state.tech.pos.X.px,b.nav.tech.at(-1)[1]]})()""")
    # 更正截止日以前的買賣紀錄不改（賣不掉就是賣不掉），市值仍用正確價格
    assert out == [1, 20, 0, 20, 2000]


def test_published_history_is_corrected_and_trades_reconcile():
    nav = {k: dict(map(tuple, v)) for k, v in BOOKS["nav"].items()}
    assert abs(nav["quant"]["2026-11-24"] - 725795) < 1
    assert abs(nav["value"]["2026-12-21"] - 713613) < 1
    assert abs(nav["tech"]["2026-11-24"] - 909917) < 1   # 沒受影響的不變
    c = BOOKS["corrected"]
    assert c["cr"] == "CR-056" and c["to"] >= "2026-12-21" and c["changed"] >= 60
    # 用交易紀錄獨立重算現金與持股
    for k, trades in BOOKS["trades"].items():
        cash, pos = 1_000_000, {}
        for t in trades:
            amt = round(t["sh"] * t["p"], 2)
            if t["side"] == "賣":
                cash += amt - t["fee"] - t["tax"]
                assert pos.pop(t["c"]) == t["sh"]
            else:
                cash -= amt + t["fee"]
                pos[t["c"]] = t["sh"]
        st = BOOKS["state"][k]
        assert abs(cash - st["cash"]) < 0.05 and pos == {c: x["sh"] for c, x in st["pos"].items()}, k
        assert abs(st["cash"] + sum(x["sh"] * x["px"] for x in st["pos"].values()) - BOOKS["nav"][k][-1][1]) < 1, k
