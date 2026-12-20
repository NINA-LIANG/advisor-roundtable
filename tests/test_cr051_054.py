"""CR-051 植入錯誤產生器、CR-052 無障礙檢查、CR-053 AI 使用揭露、CR-054 研究範圍外標示"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="需要 node")
read = lambda p: (ROOT / p).read_text(encoding="utf-8")


@needs_node
def test_every_mutation_operator_applies_exactly_once():
    out = subprocess.run(["node", "scripts/seed_faults.mjs", "--dry-run"], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "都在規則裡剛好出現一次" in out.stdout


@needs_node
def test_generator_is_reproducible_and_seals_key(tmp_path):
    """同一個種子產生同一份答案檔；12 個錯誤（每位理專 2 個、類型不同）＋ 6 個對照"""
    js = tmp_path / "t.mjs"
    js.write_text(f"""
import {{ choose, rng, CANDIDATES }} from {json.dumps((ROOT / 'scripts' / 'seed_faults.mjs').as_uri())};
const a = choose(rng(7)).map(c => c[2]), b = choose(rng(7)).map(c => c[2]), c = choose(rng(8)).map(c => c[2]);
const per = {{}}; for (const f of choose(rng(7))) (per[f[0]] ||= []).push(f[1]);
console.log(JSON.stringify({{ same: JSON.stringify(a) === JSON.stringify(b), diff: JSON.stringify(a) !== JSON.stringify(c), per, n: a.length, types: [...new Set(CANDIDATES.map(c => c[1]))] }}));
""", encoding="utf-8")
    r = json.loads(subprocess.run(["node", str(js)], capture_output=True, text=True, check=True).stdout)
    assert r["same"] and r["diff"] and r["n"] == 12
    assert all(len(v) == 2 and v[0] != v[1] for v in r["per"].values()) and len(r["per"]) == 6
    assert set(r["types"]) == {"邊界", "門檻偏移", "彙總方式", "欄位或期間", "條件遺漏", "方向或截斷"}


def test_answer_key_never_committed():
    assert "research/植入錯誤/out/" in read(".gitignore")


def test_smoke_reports_accessibility_without_failing():
    js, wf = read("scripts/smoke_live.mjs"), read(".github/workflows/smoke.yml")
    assert "axe-core" in wf and "axe.run" in js and "只報告不擋發佈" in js
    # 無障礙結果不加進 rows（rows 才會讓結束碼變 1）
    assert "fail(p, view, `無障礙" not in js


def test_about_page_discloses_ai_use():
    html = read("web/about.template.html")
    assert 'id="ai-use"' in html and "Claude Code" in html and "合併紀錄" in html
    assert "AI 工具與模型版本" in read(".github/pull_request_template.md")


def test_out_of_scope_marked():
    assert "不在現行論文研究範圍" in read("web/kb.template.html")
    assert "不在現行論文研究範圍" in read("web/study.template.html")
    assert "研究範圍外（CR-054）" in read("docs/變更分級與柱子地圖.md")
