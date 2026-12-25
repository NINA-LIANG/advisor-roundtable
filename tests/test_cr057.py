"""CR-057 六位理專輸出契約：流派結論、欄位盲區、總經注意分開標示；快照可以重跑出同樣的分數"""
import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import build_site
import contracts

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "web" / "index.template.html").read_text(encoding="utf-8")
ADV = json.loads((ROOT / "knowledge" / "advisors.zh.json").read_text(encoding="utf-8"))
CON = json.loads((ROOT / "knowledge" / "governance" / "contracts.json").read_text(encoding="utf-8"))
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="需要 node")


def test_advisor_contracts_pass():
    assert contracts.check_advisors(ADV, CON) == []


def test_visible_and_clipped_fields_partition_everything():
    every = set(CON["fields"])
    for k, a in ADV.items():
        hidden = [f for b in a["contract"]["clipped"] for f in b["fields"]]
        assert len(hidden) == len(set(hidden)) and not set(hidden) & set(a["fields"]), k
        assert set(hidden) | set(a["fields"]) == every, k


@pytest.mark.parametrize("change,word", [
    (lambda a: a["tech"]["fields"].append("pe"), "pe"),            # 開放欄位卻沒更新盲區
    (lambda a: a["tech"]["fields"].append("target_price"), "target_price"),
    (lambda a: a["value"].pop("contract"), "contract"),
    (lambda a: a["value"]["contract"]["required"].append("dy"), "dy"),
    (lambda a: a["macro"]["contract"].update(macro_dependent=False), "macro_dependent"),
    (lambda a: a["mom"]["contract"].update(basis="6 個月報酬 23.5% 以上"), "數值"),
    (lambda a: a["mom"]["contract"].update(score=2), "score")])
def test_broken_contract_is_found(change, word):
    a = copy.deepcopy(ADV)
    change(a)
    assert any(word in e for e in contracts.check_advisors(a, CON)), contracts.check_advisors(a, CON)


JS = r"""
const fs=require("fs"),vm=require("vm");
const [src,profiles,shelf,tw,gov]=[0,1,2,3,4].map(i=>fs.readFileSync(process.argv[2+i],"utf8"));
const cut=(a,b)=>src.slice(src.indexOf(a),src.indexOf(b));
const code=cut("// ---------- 台股資料","const TABS=").replace("/*TW*/",tw).replace("/*PROFILES*/",profiles).replace("/*SHELF*/",shelf)
 +";const GOV="+gov+";"+cut("// ---------- CR-057 輸出契約","// ---------- CR-057 輸出契約結束")
 +";const view=(a,d)=>{const v={c:d.c,n:d.n};PROFILES[a.key].fields.forEach(k=>v[k]=d[k]);return v};const runOne=(a,d)=>a.run(view(a,d));"
 +process.argv[7];
process.stdout.write(JSON.stringify(vm.runInNewContext(code,{Proxy})));
"""


def node(tmp_path, expr, tw=None):
    (tmp_path / "x.js").write_text(JS, encoding="utf-8")
    twp = tmp_path / "tw.json"
    twp.write_text(json.dumps(tw) if tw else (ROOT / "data" / "tw.json").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "gov.json").write_text(build_site.governance_json(), encoding="utf-8")
    r = subprocess.run(["node", str(tmp_path / "x.js"), str(ROOT / "web/index.template.html"), str(ROOT / "knowledge/advisors.zh.json"),
                        str(ROOT / "knowledge/bookshelf.zh.json"), str(twp), str(tmp_path / "gov.json"), expr], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_rules_never_read_clipped_fields(tmp_path):
    """規則如果偷讀沒開放的欄位，盲區標示就是假的"""
    bad = node(tmp_path, """(()=>{const bad=new Set();for(const st of ALL)for(const a of ADVISORS){const ok=new Set([...PROFILES[a.key].fields,"c","n"]);
      a.run(new Proxy({...st,light:"綠",rate:0,pmi:50.5},{get:(o,k)=>{if(typeof k==="string"&&!ok.has(k)&&k in o)bad.add(a.key+"."+k);return o[k]}}))}return [...bad]})()""")
    assert bad == []


@needs_node
def test_output_separates_three_parts_and_keeps_score(tmp_path):
    out = node(tmp_path, """(()=>{const res=[];const m=macroState({light:"綠",rate:0,pmi:50.5},null,false,"2026-12-22");
      for(const st of ALL)for(const a of ADVISORS){const d={...st,light:"綠",rate:0,pmi:50.5},r={a,...runOne(a,d)},o=outputOf(r,d,m);
        if(o.conclusion.score!==r.s)res.push(["score",a.key,st.c]);
        if((o.macro_notice!==null)!==(a.key==="macro"))res.push(["macro",a.key,st.c]);
        if(!o.conclusion.basis||!o.field_blindspots.length)res.push(["empty",a.key]);
        if(o.field_blindspots.some(b=>b.fields.some(f=>PROFILES[a.key].fields.includes(f))))res.push(["clip",a.key])}
      return res.slice(0,5)})()""")
    assert out == []


@needs_node
def test_limits_mark_data_problems_not_opinions(tmp_path):
    out = node(tmp_path, """(()=>{const m={status:"ok",msg:""},f=(k,d)=>{const a=ADVISORS.find(x=>x.key===k);d={...d,light:"綠",rate:0,pmi:50.5};return outputOf({a,...runOne(a,d)},d,m).limits.map(x=>x.kind)};
      const s=TW.stocks[0],e=ETFS[0],split={...s,m:[354.5,443,660,545,860,669,886,1010,1235,50.8,37.7,36.95],p:39.05};
      return {ok:f("value",{...s,pe:12}),nope:f("value",{...s,pe:null}),etf:f("value",e),split:["tech","mom","quant","value"].map(k=>f(k,{...split,pe:12})),divetf:f("div",e)}})()""")
    assert out["ok"] == [] and out["nope"] == ["missing"] and out["etf"] == ["not_applicable"] and out["divetf"] == []
    assert out["split"] == [["history"], ["history"], ["history"], []]


@needs_node
def test_macro_state(tmp_path):
    out = node(tmp_path, """(()=>{const v={light:"綠",rate:0,pmi:50.5},c=(p,x=v)=>({period:p,at:"2026-12-20",values:x}),f=(cf,set=true)=>macroState(v,cf,set,"2026-12-22").status;
      return [f(null,false),f(null),f(c("2026-11")),f(c("2026-10")),f(c("2026-09")),f(c("2026-11",{...v,pmi:48})),f(c("2027-01")),f(c("2026-12")),f(c("亂寫"))]})()""")
    assert out == ["default", "unconfirmed", "ok", "ok", "stale", "changed", "invalid", "invalid", "invalid"]


@needs_node
def test_default_macro_uses_the_checked_source(tmp_path):
    """CR-066：沒有自己設定時用人工核對的公布值，治理視圖要顯示期別；太久沒核對才提醒"""
    out = node(tmp_path, """(()=>{const f=old=>macroState({},null,false,"2026-12-25",{...GOV.backend_macro,old,msg:"x"});return [f(false),f(true),GOV.backend_macro]})()""")
    src = json.loads((ROOT / "knowledge" / "action_log.zh.json").read_text(encoding="utf-8"))["macro_source"]
    assert [o["status"] for o in out[:2]] == ["ok", "stale"] and out[0]["at"] == src["checked"] == out[2]["checked"]
    assert all(src[k] in out[0]["period"] for k in ("light", "pmi", "rate"))


@needs_node
def test_snapshot_replays_to_same_scores(tmp_path):
    snap = node(tmp_path, """(()=>{const macro={light:"黃紅",rate:-1,pmi:51.2},m=macroState(macro,{period:"2026-11",at:"2026-12-20",values:macro},true,"2026-12-22");
      const st=TW.stocks[2],d={...st,...macro},w={tech:1,macro:2,value:0,mom:1,quant:1,div:.5},rs=ADVISORS.map(a=>({a,...runOne(a,d)}));
      return snapshotOf(st,macro,m,w,rs,"2026-12-23T00:00:00Z")})()""")
    assert snap["macro"]["period"] == "2026-11" and snap["versions"]["engine_sha"] and snap["inputs"]["m"] and snap["weights"]["macro"] == 2
    p = tmp_path / "snap.json"
    p.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    run = lambda: subprocess.run(["node", str(ROOT / "scripts" / "replay_snapshot.mjs"), str(p)], capture_output=True, text=True)
    r = run()
    assert r.returncode == 0, r.stdout + r.stderr
    snap["advisors"][0]["conclusion"]["score"] += 1
    p.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    assert run().returncode == 1, "分數被改過要抓得出來"
    snap["versions"]["engine_sha"] = "0" * 16
    p.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    assert run().returncode == 3, "規則版本不同要另外說明"


def test_page_versions_match_engine():
    g = json.loads(build_site.governance_json())
    out = subprocess.run(["node", str(ROOT / "scripts" / "advisor_engine.mjs")], input='{"dates":[]}', capture_output=True, text=True)
    assert g["versions"]["engine_sha"] == json.loads(out.stdout)["engine_sha"]


def test_governance_view_is_on_both_pages():
    out, _ = build_site.pages()
    for page in ("index.html", "kb.html"):
        assert "/*GOV*/" not in out[page] and 'id="gov"' in out[page], page
        for word in ("資料快照日期", "最後確認期數", "治理狀態", "版本雜湊"):
            assert word in out[page], f"{page} {word}"


def test_snapshot_is_blocked_for_conservative_users():
    fn = SRC[SRC.index("function downloadSnapshot("):][:200]
    assert "kycBlocked(" in fn
