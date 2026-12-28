"""CR-034 互相監測改版：輪值兩人審查、事後對帳、四層面板、證交所轉址"""
import json
import shutil
import subprocess
import urllib.error
from pathlib import Path

import pytest

import fetch_twse
import net

ROOT = Path(__file__).resolve().parent.parent
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="需要 Node")


def node(js):
    code = (f'import("./scripts/monitor_ledger.mjs").then(m=>{{const out=({js});console.log(JSON.stringify(out))}})')
    r = subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


HZ = {"tech": "short", "quant": "short", "mom": "mid", "macro": "long", "value": "long", "div": "long"}


@needs_node
def test_rotation_is_balanced_crosses_horizons_and_changes_weekly():
    weeks = node('[...Array(18).keys()].map(i=>m.rotaPairs(new Date(Date.UTC(2026,10,30)+i*7*864e5).toISOString().slice(0,10)))')
    seen = set()
    for w in weeks:
        load = {k: 0 for k in HZ}
        for on, by in w["pairs"].items():
            assert len(by) == 2 and len(set(by)) == 2 and on not in by
            assert all(HZ[r] != HZ[on] for r in by)              # 審查者和被審者投資期間不同
            assert all((HZ[r] == "long") != (HZ[on] == "long") for r in by)
            for r in by:
                load[r] += 1
        assert set(load.values()) == {2}                         # 每人每週剛好審兩位
        seen.add(json.dumps(w["pairs"], sort_keys=True))
    assert len(seen) == 9                                        # 9 週一輪
    assert weeks[0]["from"] == "2026-11-30" and weeks[1]["from"] == "2026-12-07"
    same_week = node('[m.rotaPairs("2026-12-01").week,m.rotaPairs("2026-12-06").week,m.rotaPairs("2026-12-07").week]')
    assert same_week[0] == same_week[1] != same_week[2]


@needs_node
def test_review_levels_from_two_reviewers():
    out = node("""(()=>{const nm=k=>k,R={tech:{s:-1.5,why:["往下"],metrics:{"月線乖離":"-3.0%"}},
      macro:{s:0,why:[""],metrics:{}},value:{s:2,why:["便宜"],metrics:{"同業比":"60.0%"}},
      mom:{s:-1,why:["弱"],metrics:{"6月報酬":"-4.0%"}},quant:{s:0,why:[""],metrics:{z:"0.10"}},div:{s:0,why:[""],metrics:{}}};
      const P={tech:["macro","value"],macro:["tech","mom"],value:["tech","mom"],mom:["value","div"],quant:["macro","div"],div:["tech","quant"]};
      return m.ROTA.rotaReview(R,{light:"綠"},P,nm)})()""")
    by = {r["on"]: r for r in out}
    v = by["value"]                                              # 看好，技術派看股價往下、動能派也偏空
    assert v["level"] == "strong" and [f["by"] for f in v["flags"]] == ["tech", "mom"]
    assert v["flags"][0]["kind"] == "lens" and "往下走" in v["flags"][0]["msg"]
    assert by["tech"]["level"] == "weak" and by["tech"]["flags"][0]["kind"] == "dir"  # 價值派 +2 對技術派 −1.5
    assert by["quant"]["level"] == "ok"


@needs_node
def test_ledger_counts_only_new_flags_and_scores_outcomes():
    out = node("""(()=>{const K=["tech","macro","value","mom","quant","div"],z=[0,0,0,0,0,0];
      const day=(d,p,f,s)=>({d,keys:K,px:{A:p},s:{A:s||z},f});
      const days=[day("2026-11-02",100,[["rota","tech","value","A","lens","m"]],[0,0,1.5,0,0,0]),
                  day("2026-11-03",101,[],[0,0,1.5,0,0,0]),
                  day("2026-11-10",90,[],[0,0,1.5,0,0,0]),
                  day("2026-12-01",80,[],[0,0,1.5,0,0,0])];
      return m.evaluate(days,K)})()""")
    sc = out["scores"]
    assert sc["reviewers"]["tech"]["w"] == [1, 1] and sc["reviewers"]["tech"]["m"] == [1, 1]  # 提醒後跌，說中
    assert sc["advisors"]["value"]["w"] == [0, 1]                 # 看好只算第一天，後來跌，沒說中
    assert sc["base"]["w"] == [1, 1] and sc["modes"]["rota"]["w"] == [1, 1] and sc["modes"]["fixed"]["w"] == [0, 0]
    assert out["recent"][0]["hit_w"] is True and out["recent"][0]["w"] == -0.1


@needs_node
def test_review_section_lives_outside_the_engine_hash():
    """輪值審查放在 REVIEWER～health 之後：理專規則、圓桌對話、實驗題庫的 engine_sha 都不受影響"""
    src = (ROOT / "web" / "index.template.html").read_text(encoding="utf-8")
    old = subprocess.run(["git", "show", "origin/main:web/index.template.html"], cwd=ROOT, capture_output=True, text=True)
    if old.returncode:
        pytest.skip("沒有 origin/main 可比較")
    # CR-067：原本要求規則區和 main 一字不差，那只適用 CR-034 那一次；之後改規則由 core_guard 要求變更單與規格表。
    # 這裡只保留 CR-034 的主張：輪值審查那一段不在規則區裡，搬動它不會改到規則區。
    rules = src[src.index("// ---------- 台股資料"):src.index("const TABS=")]
    assert "// ---------- 輪值審查（CR-034）" not in rules and "function health(" not in rules
    assert src.index("// ---------- 輪值審查（CR-034）") > src.index("const TABS=")
    assert src.index("function health(") < src.index("// ---------- 輪值審查（CR-034）")


def test_index_page_gets_summary_without_daily_rows():
    import build_site
    d = build_site.monitor_json()
    if d == "null":
        pytest.skip("還沒有 data/monitor.json")
    d = json.loads(d)
    assert "days" not in d and {"scores", "recent", "audit", "rota"} <= set(d)


def test_redirect_loop_retries_with_cookies(monkeypatch):
    def urlopen(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 307, "Temporary Redirect", {}, None)
    monkeypatch.setattr(net.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(net, "with_cookies", lambda req, timeout: b"ok")
    assert net.fetch("https://www.twse.com.tw/x") == b"ok"


def test_site_get_falls_back_to_old_address(monkeypatch):
    calls = []

    def get(url):
        calls.append(url)
        if "/rwd/" in url:
            raise urllib.error.HTTPError(url, 404, "x", {}, None)
        return {"fields": [], "data": []}
    monkeypatch.setattr(fetch_twse, "get", get)
    assert fetch_twse.site_get("BWIBBU_d", "date=20261201") == {"fields": [], "data": []}
    assert calls[0].startswith("https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?")
    assert calls[1].startswith("https://www.twse.com.tw/exchangeReport/BWIBBU_d?")
