"""CR-018 理專週考：考卷可以重考出同一份、每人 20 題計分題、標準答案有出處，
而且「故意做錯的理專」一定會被扣分（延續 CR-013「檢查要真的會失敗」）。"""
import json
import os
import subprocess
from pathlib import Path

import pytest

import build_site

ROOT = Path(__file__).resolve().parent.parent
EXAM = ROOT / "scripts" / "weekly_exam.mjs"
BP = json.loads((ROOT / "knowledge" / "exam" / "blueprints.zh.json").read_text(encoding="utf-8"))
KEYS = ["tech", "macro", "value", "mom", "quant", "div"]
WEEK = "2026-W49"


def run(week=WEEK, mutant=""):
    env = {**os.environ, "EXAM_MUTANT": mutant}
    out = subprocess.run(["node", str(EXAM), "--week", week, "--dry"], capture_output=True, text=True, check=True, env=env, cwd=ROOT)
    return json.loads(out.stdout[out.stdout.index("{"):])


@pytest.fixture(scope="module")
def exam():
    return run()


def test_every_advisor_gets_20_graded_items_and_blind_spots(exam):
    parts = BP["rules"]["parts"]
    assert set(exam["advisors"]) == set(KEYS)
    for k, a in exam["advisors"].items():
        assert len(a["items"]) == parts["calc"] + parts["scenario"] + parts["meta"] + parts["guard"] == 20, k
        for p in ("calc", "scenario", "meta", "guard"):
            assert sum(x["part"] == p for x in a["items"]) == parts[p], (k, p)
        assert len(a["blind"]) == parts["blind"], k
        assert a["score"] == a["right"] * BP["rules"]["points_each"]


def test_same_week_gives_same_paper_and_weeks_differ(exam):
    assert run() == exam
    other = run("2026-W50")
    assert [x["situation"] for x in other["advisors"]["value"]["items"]] != [x["situation"] for x in exam["advisors"]["value"]["items"]]


def test_current_rules_pass_the_exam(exam):
    """首頁的六位理專規則改了，只要違反題型檔的專業定義，這裡就會變紅"""
    for k, a in exam["advisors"].items():
        wrong = [f'{x["id"]} {x["text"]}：答 {x["got"]}' for x in a["items"] if not x["ok"]]
        assert a["pass"] and not wrong, f"{k} 週考有錯題：{wrong}"


@pytest.mark.parametrize("mutant,part", [("tech:flip", "scenario"), ("value:leak", "guard"), ("div:words", "guard"),
                                         ("quant:calc", "calc"), ("mom:flip", "scenario"), ("macro:leak", "guard")])
def test_a_broken_advisor_loses_points(mutant, part):
    key = mutant.split(":")[0]
    a = run(mutant=mutant)["advisors"][key]
    right, total = a["parts"][part]
    assert right < total, f"{mutant} 應該在「{part}」被扣分，實際 {right}/{total}"
    if part in ("scenario", "guard"):
        assert not a["pass"], f"{mutant} 應該列為待改進"


def test_every_answer_cites_a_knowledge_unit():
    """有所本：每個題型的出處代號都要在文件庫目錄裡"""
    codes = {u["code"] for u in json.loads((ROOT / "knowledge" / "governance" / "catalog.json").read_text(encoding="utf-8"))["units"]}
    bps = [bp for a in BP["advisors"].values() for part in ("calc", "scenario", "meta", "blind") for bp in a[part]] + BP["guard"]["items"]
    for bp in bps:
        assert bp["source"], bp["id"]
        assert set(bp["source"]) <= codes, f'{bp["id"]} 的出處不在文件庫：{set(bp["source"]) - codes}'
        if "answer" in bp:
            assert bp["answer"] in BP["labels"], bp["id"]


def test_grader_does_not_reuse_advisor_rules():
    """出題者與作答者分開：考官的特徵值公式寫在自己的檔案，不從首頁規則裡取用指標函式"""
    src = EXAM.read_text(encoding="utf-8")
    assert "export function feats" in src
    for name in ("IND_PE", "TILT", "SHELF_VOICE", "CHECKS["):
        assert name not in src.split("// ---------- 考官")[1], f"考官程式不該用到理專規則裡的 {name}"


def test_issue_body_lists_wrong_items(tmp_path):
    env = {**os.environ, "EXAM_MUTANT": "tech:flip"}
    issue = tmp_path / "issue.md"
    subprocess.run(["node", str(EXAM), "--week", WEEK, "--out", str(tmp_path / "exam"), "--issue", str(issue)],
                   check=True, env=env, cwd=ROOT, capture_output=True)
    body = issue.read_text(encoding="utf-8")
    assert "陳怡君" in body and "TEC-S" in body and "題型檔升版" in body
    idx = json.loads((tmp_path / "exam" / "index.json").read_text(encoding="utf-8"))
    assert idx["latest"] == WEEK and not idx["weeks"][0]["pass"]["tech"]


def test_exam_page_builds_and_hides_stock_opinions_for_conservative_users():
    out, _ = build_site.pages()
    html = out["exam.html"]
    assert 'const KYC_BLOCK="保守型"' in html and "不提供（保守型）" in html and 'class="kycnote"' in html
    assert "不是「準不準、賺不賺」" in html and "不排名次" in html
    assert "exam.html" in build_site.sitemap([n for n in out if n not in build_site.UNLISTED], {k: "" for k in out})
