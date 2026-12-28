"""CR-067（5A 只在全市場都沒有本益比資料時才會發生，這裡用全部 pe 設成 0 的資料模擬）：規格表 1.0 的決定落實到程式，六位理專「規則條件」說明照分數門檻寫（需求者 2026-12-28 選「改說明文字，規則不動」）"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "web" / "index.template.html").read_text(encoding="utf-8")
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="需要 node")

JS = r"""
const fs=require("fs"),vm=require("vm");
const [src,profiles,shelf,inp]=[0,1,2,3].map(i=>fs.readFileSync(process.argv[2+i],"utf8"));
const shared=src.slice(src.indexOf("// ---------- 台股資料"),src.indexOf("const TABS="));
const calc=src.slice(src.indexOf("// ---------- CR-046 算式欄"),src.indexOf("function calcOf("));
const J=JSON.parse(inp);
const env=(mkt)=>shared.replace("/*TW*/",JSON.stringify({asof:"",dates:[],stocks:mkt?J.stocks:J.stocks.map(x=>({...x,pe:0})),etfs:J.etfs||[],ind_pe:mkt?J.ind_pe:{},mkt_pe:mkt?J.mkt_pe:null})).replace("/*PROFILES*/",profiles).replace("/*SHELF*/",shelf)+calc;
const body=`;(()=>{const A=k=>ADVISORS.find(a=>a.key===k),out={};
 const st={...TW.stocks[0],light:"綠",rate:0,pmi:50.5};
 const flat={...st,m:Array(12).fill(100),p:100,ma:100};
 out.flat=[A("quant").run(flat).s,A("quant").run(flat).tb,A("quant").run(flat).why[0],CALC.quant(flat).s];
 try{A("macro").run({...st,light:"橘"});out.badLight="no error"}catch(e){out.badLight=e.message}
 try{CALC.macro({...st,light:"橘"});out.badLightCalc="no error"}catch(e){out.badLightCalc=e.message}
 const mac=[];for(const rate of [-1,0,1])for(const pmi of [48,50.5])for(const s0 of TW.stocks){const r=A("macro").run({...s0,light:"綠",rate,pmi});
   const m=r.entry.match(/合計 ([+−]?[\\d.]+)/);const v=m?Number(m[1].replace("−","-").replace("+","")):NaN;if(v!==r.s)mac.push(s0.c)}
 out.macroBad=mac.length;
 out.oldText=[...TW.stocks,...TW.etfs].flatMap(s0=>ADVISORS.map(a=>a.run({...s0,light:"綠",rate:0,pmi:50.5}).entry)).filter(t=>/條件都有利|回落 10%|平常的波動幅度|打八折/.test(t)).length;
 return out})()`;
const noBase=`;(()=>{const A=k=>ADVISORS.find(a=>a.key==="value");const s0={...TW.stocks[0],pe:12};const r=A().run(s0);return [r.s,r.tb,r.why[0],CALC.value(s0).s]})()`;
process.stdout.write(JSON.stringify({main:vm.runInNewContext(env(true)+body,{}),nobase:vm.runInNewContext(env(false)+noBase,{})}));
"""


@needs_node
def test_edge_cases_and_rule_texts(tmp_path):
    js = tmp_path / "c.js"
    js.write_text(JS, encoding="utf-8")
    out = subprocess.run(["node", str(js), str(ROOT / "web/index.template.html"), str(ROOT / "knowledge/advisors.zh.json"),
                          str(ROOT / "knowledge/bookshelf.zh.json"), str(ROOT / "data/tw.json")], capture_output=True, text=True, check=True)
    r = json.loads(out.stdout)
    m = r["main"]
    assert m["flat"][:2] == [0, -99] and "價格沒有波動" in m["flat"][2] and m["flat"][3] == 0     # 6A
    assert "景氣燈號只能是" in m["badLight"] and "景氣燈號只能是" in m["badLightCalc"]            # 4A
    assert m["macroBad"] == 0          # 林思遠說明的合計等於分數
    assert m["oldText"] == 0           # 和分數門檻不一致的舊說明都不見了
    assert r["nobase"][:2] == [0, -99] and "沒有比較基準" in r["nobase"][2] and r["nobase"][3] == 0  # 5A


def test_tie_break_by_code_everywhere():
    """2A：所有前 N 名排序，分數與排序依據都相同時代號小的優先"""
    files = {"web/index.template.html": "x.st.c<y.st.c", "web/sim.template.html": "x.st.c<y.st.c", "web/lab.template.html": "x.c<y.c",
             "scripts/action_log.mjs": "x.c < y.c", "scripts/advisor_desk.mjs": "x.c < y.c", "scripts/weekly_exam.mjs": "a[0].c < b[0].c"}
    for f, needle in files.items():
        t = (ROOT / f).read_text(encoding="utf-8")
        assert needle in t, f
        assert "y.tb-x.tb).slice" not in t and "y.tb - x.tb).slice" not in t, f


def test_spec_records_cr067_and_stays_frozen():
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import core_guard
    spec = (ROOT / "docs/規則規格表.md").read_text(encoding="utf-8")
    assert core_guard.spec_frozen(spec)
    assert "| 1.1 | 2026-12-28 |" in spec and "規則參考價 |" not in spec
