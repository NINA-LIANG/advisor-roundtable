"""CR-046 算式欄、CR-047 資料日與輸入值下載

算式欄（CALC）放在規則區外、不改 engine_sha；但它是照規格表另寫一份，所以這裡用黃金樣本的全部股票、
各種總經情境檢查：算式最後的分數必須和六位理專規則算出的分數一模一樣。
"""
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
const J=JSON.parse(inp),stocks=J.stocks,etfs=J.etfs||[];
const code=shared.replace("/*TW*/",JSON.stringify({asof:"",dates:[],stocks,etfs,ind_pe:J.ind_pe,mkt_pe:J.mkt_pe})).replace("/*PROFILES*/",profiles).replace("/*SHELF*/",shelf)+calc+`
;(()=>{const view=(a,d)=>{const v={c:d.c,n:d.n};(PROFILES[a.key]?.fields||Object.keys(d)).forEach(k=>v[k]=d[k]);return v};
 const bad=[];let n=0;
 for(const light of ["藍","黃藍","綠","黃紅","紅"])for(const rate of [-1,0,1])for(const pmi of [48,50,50.5]){
  for(const st of [...TW.stocks,...(TW.etfs||[])]){const d={...st,light,rate,pmi};
   for(const a of ADVISORS){if(a.key!=="macro"&&(light!=="綠"||rate||pmi!==50.5))continue;
    const v=view(a,d),r=a.run(v),c=CALC[a.key](v);n++;
    if(c.s!==r.s||!c.text.trim())bad.push([st.c,a.key,light,rate,pmi,r.s,c.s,c.text])}}}
 return {n,bad:bad.slice(0,3).map(b=>b.join(" | "))}})()`;
process.stdout.write(JSON.stringify(vm.runInNewContext(code,{})));
"""


@needs_node
@pytest.mark.parametrize("inp", ["tests/golden/opinions_input.json", "data/tw.json"])
def test_calc_score_equals_rule_score_for_every_golden_stock(tmp_path, inp):
    js = tmp_path / "check.js"
    js.write_text(JS, encoding="utf-8")
    out = subprocess.run(["node", str(js), str(ROOT / "web" / "index.template.html"), str(ROOT / "knowledge" / "advisors.zh.json"),
                          str(ROOT / "knowledge" / "bookshelf.zh.json"), str(ROOT / inp)],
                         capture_output=True, text=True, check=True)
    res = json.loads(out.stdout)
    assert res["n"] > 2000
    assert res["bad"] == [], res["bad"]


def test_calc_lives_outside_engine_section():
    engine = SRC[SRC.index("// ---------- 台股資料"):SRC.index("const TABS=")]
    assert "CALC" not in engine and "CR-046" not in engine
    assert SRC.index("// ---------- CR-046 算式欄") > SRC.index("const TABS=")


def test_summary_table_has_formula_column_date_and_csv():
    assert '<th scope="col">算式</th>' in SRC and 'id="sumAsof"' in SRC
    assert 'id="sumCsv"' in SRC and "function inputCsv(" in SRC
    # 保守型看個股時不給下載鈕（第四條）
    assert '(blocked||!s.c?"":' in SRC

