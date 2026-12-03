"""CR-036 互相監測結果層加外部基準：共識看好／不看好的平均報酬、0050 同期報酬、上漲比例"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="需要 Node")
KEYS = ["tech", "macro", "value", "mom", "quant", "div"]


def evaluate(days):
    code = ('import("./scripts/monitor_ledger.mjs").then(m=>{'
            f'const r=m.evaluate({json.dumps(days)},{json.dumps(KEYS)});console.log(JSON.stringify(r.scores))}})')
    r = subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def day(d, px, s):
    return {"d": d, "keys": KEYS, "px": px, "s": s, "f": []}


# AAA 四人看好、BBB 四人不看好、CCC 三比三不算共識；0050 是基準
DAYS = [
    day("2026-11-02", {"AAA": 100, "BBB": 100, "CCC": 100, "0050": 100},
        {"AAA": [2, 1, 1, 1, 0, -1], "BBB": [-2, -1, -1, -1, 0, 1], "CCC": [1, 1, 1, -1, -1, -1], "0050": [0] * 6}),
    day("2026-11-09", {"AAA": 110, "BBB": 95, "CCC": 90, "0050": 102},
        {"AAA": [0] * 6, "BBB": [0] * 6, "CCC": [0] * 6, "0050": [0] * 6}),
]


@needs_node
def test_bench_groups_by_consensus_and_compares_with_0050():
    b = evaluate(DAYS)["bench"]
    assert b["code"] == "0050"
    w = b["w"]
    assert w["bull"] == [10.0, 1]          # AAA 共識看好，一週後 +10%
    assert w["bear"] == [-5.0, 1]          # BBB 共識不看好，一週後 −5%
    assert w["etf"] == [2.0, 1]            # 0050 同期 +2%
    assert w["up"] == [2, 4]               # AAA、0050 上漲；BBB、CCC 下跌
    assert b["m"]["bull"] == [None, 0]     # 還沒到一個月，沒有資料


@needs_node
def test_bench_does_not_change_existing_scores():
    s = evaluate(DAYS)
    assert set(s) >= {"reviewers", "advisors", "modes", "base", "checked"}
    assert s["advisors"]["tech"]["w"] == [2, 3]   # 陳怡君看好 AAA 漲、不看好 BBB 跌、看好 CCC 卻跌：原本的算法不變


def test_results_layer_shows_bench():
    html = (ROOT / "web" / "index.template.html").read_text(encoding="utf8")
    i = html.index("// 結果層")
    part = html[i:html.index("// 流程層", i)]
    assert "sc.bench" in part and "0050" in part
    assert "共識看好" in part and "共識不看好" in part
