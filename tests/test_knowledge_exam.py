"""CR-030 理專週考第一科「知識筆試」：題目從文件庫自動產生且自我檢查合格、可重出同一份，
出處閘門真的會扣分，沒有權杖時記缺考而不是 0 分。不連網，用假的作答者。"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kb_gate  # noqa: E402
import knowledge_exam as ke  # noqa: E402

WEEK = "2026-W49"
CAT = kb_gate.load_catalog(kb_gate.PUBLIC)


@pytest.mark.parametrize("key", ke.KEYS)
def test_20_self_checked_questions_per_advisor(key):
    qs, _ = ke.generate(WEEK, key, CAT)
    assert len(qs) == 20 == sum(n for _, n in ke.MIX)
    assert len({q["id"] for q in qs}) == 20 and len({q["text"] for q in qs}) == 20
    for q in qs:
        assert ke.self_check(q, CAT) == "", q["id"]
        assert q["options"][ke.LETTERS.index(q["answer"])] == q["answer_text"]
    own = [q for q in qs if q["type"].startswith("concept")]
    assert own and all(q["source"][0].startswith(f"CON-{ke.SCHOOL[key]}-") for q in own), "概念卡題要考自己流派"


def test_same_week_same_paper_and_weeks_differ():
    a, _ = ke.generate(WEEK, "value", CAT)
    assert a == ke.generate(WEEK, "value", CAT)[0]
    assert [q["text"] for q in a] != [q["text"] for q in ke.generate("2026-W50", "value", CAT)[0]]


def test_self_check_rejects_bad_questions():
    q, _ = ke.generate(WEEK, "div", CAT)
    bad = dict(q[0], answer_text="這句話不在任何段落裡")
    assert ke.self_check(bad, CAT)
    assert ke.self_check(dict(q[0], options=[q[0]["options"][0]] * 4), CAT) == "選項重複"
    calc = next(x for x in q if x["type"] == "calc")
    assert ke.self_check(dict(calc, note="不存在的公式"), CAT)


def test_retrieval_only_uses_units_the_role_may_read():
    allowed = kb_gate.allowed_units(CAT, "staff", "tech")
    for q in ke.generate(WEEK, "tech", CAT)[0]:
        assert set(ke.retrieve(q, allowed)) <= set(allowed)


def run(mode):
    return ke.run(WEEK, CAT, ke.mock_answerer(mode))


def test_oracle_scores_high_and_gate_is_applied():
    res = run("oracle")
    for k, a in res["advisors"].items():
        assert a["status"] == "已考" and a["raw_right"] == 20, k
        # 答案對但引用的段落沒被取回的題目，出處閘門會擋下
        assert a["right"] == sum(x["retrieved_has_source"] for x in a["items"]), k
        assert a["score"] >= 80, k


def test_right_answer_without_citation_scores_zero():
    for a in run("nocite")["advisors"].values():
        assert a["raw_right"] == 20 and a["right"] == 0 and a["score"] == 0
        assert all("沒有附任何段落代號" in x["gate_reasons"][0] for x in a["items"])


def test_wrong_answers_score_zero():
    assert all(a["score"] == 0 for a in run("wrong")["advisors"].values())


def test_no_model_means_absent_not_zero():
    res = run("blank")
    assert res["status"] == "缺考"
    for a in res["advisors"].values():
        assert a["status"] == "缺考" and a["score"] is None and len(a["items"]) == 20


def test_cli_without_token_writes_absent_paper(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    subprocess.run([sys.executable, str(ROOT / "scripts" / "knowledge_exam.py"), "--week", WEEK, "--out", str(tmp_path)], check=True, env=env, cwd=ROOT, capture_output=True)
    res = json.loads((tmp_path / f"{WEEK}-knowledge.json").read_text(encoding="utf-8"))
    assert res["status"] == "缺考" and "權杖" in res["advisors"]["tech"]["reason"]


def test_model_prompt_has_no_answer_key():
    qs, _ = ke.generate(WEEK, "quant", CAT)
    allowed = kb_gate.allowed_units(CAT, "staff", "quant")
    batch = [(q, ke.retrieve(q, allowed)) for q in qs[:5]]
    text = json.dumps(ke.prompt("quant", batch, allowed), ensure_ascii=False)
    assert '"answer": "' not in text and "answer_text" not in text
