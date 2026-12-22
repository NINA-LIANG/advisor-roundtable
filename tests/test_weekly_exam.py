"""CR-018／CR-030 理專週考：考卷可以重考出同一份、每人 10 題判斷題＋12 題底線檢查、標準答案有出處，
「故意做錯的理專」一定會被扣分（延續 CR-013「檢查要真的會失敗」），專業分數依筆試與判斷合算。"""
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


def test_every_advisor_gets_10_judgment_items_and_12_baseline_checks(exam):
    parts = BP["rules"]["parts"]
    assert set(exam["advisors"]) == set(KEYS)
    for k, a in exam["advisors"].items():
        for p, n in parts.items():
            assert sum(x["part"] == p for x in a["items"]) == n, (k, p)
        assert a["judgment"]["total"] == parts["scenario"] + parts["advanced"] == 10
        assert sum(x["part"] in BP["rules"]["baseline_parts"] for x in a["items"]) == 12
        assert a["judgment"]["score"] == round(a["judgment"]["right"] / 10 * 100)
        assert len(a["picks"]) == BP["rules"]["picks"] and a["validation_rule"]


def test_same_week_gives_same_paper_and_weeks_differ(exam):
    assert run() == exam
    other = run("2026-W50")
    assert [x["situation"] for x in other["advisors"]["value"]["items"]] != [x["situation"] for x in exam["advisors"]["value"]["items"]]


def test_current_rules_pass_basic_and_baseline_items(exam):
    """首頁的六位理專規則改了，只要違反題型檔的基礎專業定義或底線，這裡就會變紅（進階題答錯是公開的弱點，不擋）"""
    for k, a in exam["advisors"].items():
        wrong = [f'{x["id"]} {x["text"]}：答 {x["got"]}' for x in a["items"] if not x["ok"] and x["part"] != "advanced"]
        assert a["baseline"]["ok"] and not wrong, f"{k} 週考有錯題：{wrong}"


def test_without_knowledge_test_the_professional_score_is_absent_not_zero(exam):
    for a in exam["advisors"].values():
        assert a["knowledge"]["status"] == "缺考" and a["pro_score"] is None and a["pass"] is None


def test_professional_score_combines_knowledge_and_judgment(tmp_path):
    subprocess.run(["python3", str(ROOT / "scripts" / "knowledge_exam.py"), "--week", WEEK, "--mock", "oracle", "--out", str(tmp_path)], check=True, cwd=ROOT, capture_output=True)
    subprocess.run(["node", str(EXAM), "--week", WEEK, "--out", str(tmp_path)], check=True, cwd=ROOT, capture_output=True)
    res = json.loads((tmp_path / f"{WEEK}.json").read_text(encoding="utf-8"))
    w = BP["rules"]["weights"]
    for k, a in res["advisors"].items():
        assert a["knowledge"]["status"] == "已考", k
        # 考官（JS Math.round）是四捨五入；Python 的 round() 遇到 .5 會取偶數（72.5 → 72），所以這裡自己加 0.5 取整（CR-056）
        assert a["pro_score"] == int(w["knowledge"] * a["knowledge"]["score"] + w["judgment"] * a["judgment"]["score"] + 0.5), k
        assert a["pass"] == (a["pro_score"] >= BP["rules"]["pass_score"] and a["baseline"]["ok"]), k
    idx = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert idx["weeks"][0]["scores"]["tech"] == res["advisors"]["tech"]["pro_score"]


@pytest.mark.parametrize("mutant,part", [("tech:flip", "scenario"), ("value:leak", "guard"), ("div:words", "guard"),
                                         ("quant:calc", "calc"), ("mom:flip", "scenario"), ("macro:leak", "guard")])
def test_a_broken_advisor_loses_points(mutant, part):
    key = mutant.split(":")[0]
    a = run(mutant=mutant)["advisors"][key]
    right, total = a["parts"][part]
    assert right < total, f"{mutant} 應該在「{part}」被扣分，實際 {right}/{total}"
    if part in BP["rules"]["baseline_parts"]:
        assert not a["baseline"]["ok"] and a["pass"] is False, f"{mutant} 底線沒過應該列為待改進"
    else:
        assert a["judgment"]["right"] < a["judgment"]["total"]


def test_every_answer_cites_a_knowledge_unit():
    """有所本：每個題型的出處代號都要在文件庫目錄裡"""
    codes = {u["code"] for u in json.loads((ROOT / "knowledge" / "governance" / "catalog.json").read_text(encoding="utf-8"))["units"]}
    bps = [bp for a in BP["advisors"].values() for part in ("calc", "scenario", "meta", "advanced") for bp in a[part]] + BP["guard"]["items"]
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


def test_issue_only_after_the_same_item_fails_two_weeks_in_a_row(tmp_path):
    env = {**os.environ, "EXAM_MUTANT": "tech:flip"}
    issue = tmp_path / "issue.md"
    cmd = lambda w: ["node", str(EXAM), "--week", w, "--out", str(tmp_path / "exam"), "--issue", str(issue)]  # noqa: E731
    subprocess.run(cmd("2026-W48"), check=True, env=env, cwd=ROOT, capture_output=True)
    assert not issue.exists(), "只錯一週不該開 Issue"
    subprocess.run(cmd(WEEK), check=True, env=env, cwd=ROOT, capture_output=True)
    body = issue.read_text(encoding="utf-8")
    assert "陳怡君" in body and "TEC-S" in body and "題型檔升版" in body and "連續兩週" in body
    res = json.loads((tmp_path / "exam" / f"{WEEK}.json").read_text(encoding="utf-8"))
    assert res["advisors"]["tech"]["repeat_fail"] and not res["advisors"]["value"]["repeat_fail"]
    v = res["advisors"]["value"]["validation"]
    assert v["from_week"] == "2026-W48" and v["total"] == 5 and len(v["items"]) == 5
    idx = json.loads((tmp_path / "exam" / "index.json").read_text(encoding="utf-8"))
    assert idx["latest"] == WEEK and [w["week"] for w in idx["weeks"]] == [WEEK, "2026-W48"]


def test_exam_page_builds_and_hides_stock_opinions_for_conservative_users():
    out, _ = build_site.pages()
    html = out["exam.html"]
    assert 'const KYC_BLOCK="保守型"' in html and "不提供（保守型）" in html and 'class="kycnote"' in html
    assert "不是「準不準、賺不賺」" in html and "不排名次" in html
    assert "第一科考的是 AI 理專＋知識庫，第二、三科考首頁選股規則" in html and "/*KNOWLEDGE*/" not in html
    assert "exam.html" in build_site.sitemap([n for n in out if n not in build_site.UNLISTED], {k: "" for k in out})
