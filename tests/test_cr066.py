"""CR-066 林思遠用的預設總經條件：換成最新公布值、標明期別，全站只存一份"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import build_site

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "knowledge" / "action_log.zh.json").read_text(encoding="utf-8"))
RATE_WORD = {-1: "降息", 0: "不變", 1: "升息"}
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="需要 Node")


def tpl(name):
    return (ROOT / "web" / f"{name}.template.html").read_text(encoding="utf-8")


def test_label_matches_the_values_and_names_the_period():
    m, s = CFG["macro"], CFG["macro_source"]
    assert m["light"] in ("藍", "黃藍", "綠", "黃紅", "紅") and m["rate"] in RATE_WORD and 30 <= m["pmi"] <= 70
    for part in (f"{m['light']}燈", RATE_WORD[m["rate"]], f"PMI {m['pmi']}"):
        assert part in s["label"], part
    for period in (s["light"], s["pmi"]):
        y, mo = period.split("-")
        assert f"{y} 年 {int(mo)} 月" in s["label"]
    assert s["rate"] in s["label"]
    assert max(s["light"], s["pmi"]) < s["checked"][:7] and s["rate"] <= s["checked"]


def test_macro_holds_only_the_three_inputs():
    """macro 會整份併進每檔股票的欄位，多放別的鍵會蓋掉股票資料"""
    assert set(CFG["macro"]) == {"light", "rate", "pmi"}


@pytest.mark.parametrize("name", ["index", "sim", "lab"])
def test_pages_read_the_single_copy(name):
    t = tpl(name)
    assert t.count("/*MACRO*/") == 1
    assert not re.search(r'light:"綠",rate:0,pmi:50\.5', t)
    assert "50.5" not in t


def test_built_pages_carry_the_values():
    got = json.loads(build_site.macro_json())
    assert got == {**CFG["macro"], "label": CFG["macro_source"]["label"], "checked": CFG["macro_source"]["checked"]}


def cut(t, a, b):
    i = t.index(a)
    return t[i:t.index(b, i)]


@needs_node
def test_user_setting_wins_and_old_check_is_flagged():
    t = tpl("index")
    code = cut(t, "const MACRO_DEF=", "let state={}").replace("/*MACRO*/", build_site.macro_json())
    js = """const run=(saved,asof)=>{const store={get:(k,d)=>k in saved?saved[k]:d};const TW={asof};%s;return {macro,msg:macroMsg()}};
      console.log(JSON.stringify([run({},"2026-12-28"),run({light:"藍",rate:-1,pmi:48},"2026-12-28"),run({},"2027-03-01")]))""" % code
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    fresh, mine, stale = json.loads(r.stdout)
    assert fresh["macro"] == CFG["macro"] and fresh["msg"]["lv"] == "ok" and CFG["macro_source"]["label"] in fresh["msg"]["msg"]
    assert mine["macro"] == {"light": "藍", "rate": -1, "pmi": 48} and "你設定" in mine["msg"]["msg"]
    assert stale["msg"]["lv"] == "warn"


@needs_node
def test_journal_and_log_name_the_period():
    js = """import {readFileSync} from "node:fs";import {makeContext,journal,newAccount} from "./scripts/advisor_desk.mjs";
      const tw=JSON.parse(readFileSync("data/tw.json","utf8")),x=makeContext(tw);
      console.log(JSON.stringify(journal("macro",x,tw.asof,null,[],[],newAccount(),[])))"""
    r = subprocess.run(["node", "--input-type=module", "-e", js], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert CFG["macro_source"]["label"] in r.stdout
    assert "macro_source: cfg.macro_source" in (ROOT / "scripts" / "action_log.mjs").read_text(encoding="utf-8")
    assert "macro_source" in tpl("report")
