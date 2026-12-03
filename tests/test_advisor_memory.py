"""CR-029 理專記憶：記什麼、怎麼濃縮與遺忘、學習筆記與提案、記憶不進選股規則與考場"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
KEYS = ["tech", "macro", "value", "mom", "quant", "div"]
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="需要 Node")


def node(js):
    code = (f'import("./scripts/advisor_memory.mjs").then(m=>{{const out=({js});console.log(JSON.stringify(out))}})')
    r = subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


# 假的上班日：n 天，從 2026-01-05 起只算平日；got(i,k) 決定第 i 天誰被提醒
FAKE = """const fakeDays=(n,got)=>{const out=[];const t=new Date("2026-01-05T00:00:00Z");
  while(out.length<n){const wd=t.getUTCDay();if(wd>0&&wd<6){const i=out.length,d=t.toISOString().slice(0,10);
    const journals=Object.fromEntries(m.KEYS.map(k=>[k,{name:"N"+k,top:[String(1000+(i%5)),"2330","0050"],lines:{worry:[]}}]));
    const talks=[];m.KEYS.forEach(k=>{const r=got(i,k);if(r)talks.push({type:"review",by:"mom",on:k,c:"2330",risk:r})});
    out.push({asof:d,journals,talks,report:{accounts:Object.fromEntries(m.KEYS.map(k=>[k,{trades_today:i%7===0?2:0}]))}})}
    t.setUTCDate(t.getUTCDate()+1)}return out};"""


def test_real_archive_builds_six_files_with_tenure_equal_to_archive_days():
    r = subprocess.run(["node", "scripts/advisor_memory.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    n = sum(1 for p in (ROOT / "data" / "archive").glob("????-??-??.json")
            if json.loads(p.read_text(encoding="utf-8")).get("desk"))
    for k in KEYS:
        m = json.loads((ROOT / "data" / "memory" / f"{k}.json").read_text(encoding="utf-8"))
        assert m["key"] == k and m["tenure"]["days"] == n
    idx = json.loads((ROOT / "data" / "memory" / "index.json").read_text(encoding="utf-8"))
    assert idx["keys"] == KEYS


def test_same_input_same_memory():
    a, b = node("[m.buildAll(m.loadInputs().days,m.loadInputs().exams),m.buildAll(m.loadInputs().days,m.loadInputs().exams)]")
    assert a == b


def test_rule_engines_and_exam_never_read_memory():
    """選股規則、晨報、辦公室分數與考官都不讀 data/memory：有沒有記憶，分數與黃金樣本都一樣"""
    for f in ["web/index.template.html", "scripts/advisor_engine.mjs", "scripts/advisor_desk.mjs", "scripts/action_log.mjs",
              "scripts/weekly_exam.mjs", "scripts/kb_gate.py", "scripts/backfill_desk.mjs"]:
        p = ROOT / f
        if p.exists():
            src = p.read_text(encoding="utf-8")
            assert "data/memory" not in src and "advisor_memory" not in src, f


def test_decay_keeps_30_days_then_weeks_and_pinned_items():
    out = node("(()=>{" + FAKE + """
      const days=fakeDays(60,()=>null);
      const exams=[{week:"2026-W02",advisors:{tech:{pro_score:60,pass:false,items:[{bp:"BP-A",ok:false}]}}}];
      const mm=m.buildAll(days,exams).tech;
      return {recent:mm.recent.length,first:mm.recent.at(-1).d,weeks:mm.weeks.length,wdays:mm.weeks.reduce((s,w)=>s+w.days,0),
        fail:mm.milestones.filter(x=>x.kind==="exam_fail").length,exams:mm.exams.length,size:JSON.stringify(mm).length,days:mm.tenure.days}})()""")
    assert out["recent"] == 30 and out["days"] == 60
    assert out["wdays"] == 30 and out["weeks"] >= 6
    assert out["fail"] == 1 and out["exams"] == 1
    assert out["size"] < 150 * 1024


def test_long_history_rolls_into_quarters_and_stays_under_150kb():
    out = node("(()=>{" + FAKE + """
      const mm=m.buildAll(fakeDays(800,(i,k)=>i%2?"動能面":null),[]).value;
      return {weeks:mm.weeks.length,quarters:mm.quarters.length,bytes:Buffer.byteLength(JSON.stringify(mm)),
        total:mm.recent.length+mm.weeks.reduce((s,w)=>s+w.days,0)+mm.quarters.reduce((s,w)=>s+w.days,0)}})()""")
    assert out["weeks"] <= 52 and out["quarters"] >= 1
    assert out["total"] == 800, "濃縮不能弄丟天數"
    assert out["bytes"] <= 150 * 1024


def test_note_after_three_reminders_and_improved_after_eight_quiet_weeks():
    out = node("(()=>{" + FAKE + """
      const two=m.buildAll(fakeDays(10,(i,k)=>k==="value"&&i<2?"動能面":null),[]).value.notes.length;
      const three=m.buildAll(fakeDays(10,(i,k)=>k==="value"&&i<3?"動能面":null),[]).value.notes;
      const later=m.buildAll(fakeDays(3+45,(i,k)=>k==="value"&&i<3?"動能面":null),[]).value;
      return {two,three:three.map(n=>[n.topic,n.status,n.refs]),later:later.notes.map(n=>n.status),
        done:later.milestones.some(x=>x.kind==="note_done")}})()""")
    assert out["two"] == 0
    assert out["three"] == [["動能面", "進行中", ["CON-MOM-03"]]]
    assert out["later"] == ["已改善"] and out["done"]


def test_proposals_are_drafts_without_stock_codes_and_engine_fields():
    out = node("(()=>{" + FAKE + """
      const mm=m.buildAll(fakeDays(40,(i,k)=>k==="tech"&&i%3===0?"估值面":null),[]).tech;
      return {p:mm.proposals,notes:mm.notes.map(n=>n.text),keys:Object.keys(mm)}})()""")
    assert len(out["p"]) == 1
    p = out["p"][0]
    assert p["status"] == "草稿（不生效）" and "不會生效" in p["text"]
    for t in [p["text"], *out["notes"]]:
        assert not re.search(r"\b\d{4,6}\b", t.replace("2026-", "")), t
    # 記憶檔沒有規則引擎會用的欄位（權重、分數、門檻）
    assert not {"w", "weight", "weights", "s", "score", "threshold"} & set(out["keys"])


def test_no_exam_data_is_fine_and_v2_exam_is_read():
    out = node("""(()=>{""" + FAKE + """
      const days=fakeDays(15,()=>null);
      const none=m.buildAll(days,[]).quant;
      const v2=[{week:"2026-W02",advisors:{quant:{pro_score:85,pass:true,items:[{bp:"BP-X",ok:false},{bp:"BP-Y",ok:true}],repeat_fail:[],validation:{hits:2,total:5,rule:"r",items:[]}}}},
                {week:"2026-W03",advisors:{quant:{pro_score:70,pass:false,items:[{bp:"BP-X",ok:false}],repeat_fail:["BP-X"],validation:null}}}];
      const mm=m.buildAll(days,v2).quant;
      return {none:[none.exams.length,none.review.length],ex:mm.exams,notes:mm.notes.map(n=>[n.kind,n.topic]),review:mm.review,
        ms:mm.milestones.map(x=>x.kind)}})()""")
    assert out["none"] == [0, 0]
    assert [x["score"] for x in out["ex"]] == [85, 70]
    assert out["ex"][0]["wrong"] == ["BP-X"] and out["ex"][0]["validation"]["hits"] == 2
    assert ["exam", "BP-X"] in out["notes"] and out["review"] == ["BP-X"]
    assert {"first_exam", "first_pass", "exam_fail"} <= set(out["ms"])


def test_cr018_exam_format_is_read():
    out = node("""(()=>{""" + FAKE + """
      const mm=m.buildAll(fakeDays(5,()=>null),[{week:"2026-W01",advisors:{div:{score:90,pass:true,items:[{id:"q1",ok:true}]}}}]).div;
      return mm.exams})()""")
    assert out[0]["score"] == 90 and out[0]["pass"] is True


def test_no_banned_words_in_voice():
    out = node("[m.BANNED, JSON.stringify(m.VOICE)]")
    banned, voice = out
    assert banned, "讀不到憲章禁語清單"
    assert not [w for w in banned if w in voice]


def test_desk_page_masks_codes_for_conservative_users():
    src = (ROOT / "web" / "desk.template.html").read_text(encoding="utf-8")
    seg = src[src.index("// ---------- 員工檔案"):src.index("renderOffice();renderReport();renderBooks();renderMemory()")]
    assert "const codes=xs=>" in seg and "hideC(c)?HIDDEN" in seg
    # 逐日紀錄的代號都經過 codes() 遮蔽，不直接輸出 e.top / e.in / g.c
    assert not re.search(r"\$\{esc\((e\.top|e\.in|e\.out|g\.c)", seg)
    for w in ["排行", "第一名", "最厲害", "誰比較"]:
        assert w not in seg
    assert 'data-p="memory"' in src and "/*MEMORY*/" in src
