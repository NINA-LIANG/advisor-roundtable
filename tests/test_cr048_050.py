"""CR-048 黃金樣本核准紀錄、CR-049 週考審閱標示、CR-050 停更獨立察覺"""
import datetime as dt
import json
from pathlib import Path

import build_site
import golden_guard
import stale_watch

ROOT = Path(build_site.ROOT)
LOG = "| CR-048 |"
MD1 = (ROOT / "tests" / "golden" / "核准紀錄.md").read_text(encoding="utf-8")
OLD = {"綠燈 1101": {"tech": 2, "macro": -0.5, "value": -1, "mom": 1, "quant": -2, "div": -1, "alerts": ["tech"]},
       "綠燈 1102": {"tech": 2, "macro": -0.5, "value": 2, "mom": 1, "quant": -2, "div": 2, "alerts": []}}
NEW = json.loads(json.dumps(OLD))
NEW["綠燈 1101"]["value"] = 0
NEW["綠燈 1102"]["alerts"] = ["div"]


def row(ver, cr, n, reason):
    return MD1 + f"| {ver} | 2027-01-02 | {cr} | {n} | changes/v{ver}.txt | {reason} |\n"


# ---------- CR-048 ----------
def test_unchanged_golden_passes():
    j = json.dumps(OLD)
    assert golden_guard.problems(j, j, MD1, MD1, "", LOG) == []


def test_changed_golden_needs_a_complete_new_row():
    o, n = json.dumps(OLD), json.dumps(NEW)
    assert "沒有新的一列" in golden_guard.problems(o, n, MD1, MD1, "CR-048", LOG)[0]
    assert golden_guard.problems(o, n, MD1, row(2, "CR-048", 2, "價值派門檻依 CR-048 調整"), "依 CR-048", LOG) == []
    errs = golden_guard.problems(o, n, MD1, row(3, "CR-???", 5, "待填理由"), "", LOG)
    assert len(errs) == 4   # 版本、CR、筆數、理由
    assert "PR 說明" in golden_guard.problems(o, n, MD1, row(2, "CR-048", 2, "理由"), "", LOG)[0]


def test_count_matches_golden_test_diff():
    import test_golden_opinions
    assert golden_guard.count_changes(OLD, NEW) == len(test_golden_opinions.diff(OLD, NEW)) == 2


# ---------- CR-049 ----------
def test_exam_review_state_tracks_blueprint_sha():
    st = build_site.exam_review_state()
    rv = json.loads((ROOT / "knowledge" / "exam" / "review.zh.json").read_text(encoding="utf-8"))["reviews"]
    assert len(st["sha"]) == 16
    # 有同一個 SHA 的審閱紀錄才算已審閱；題型檔改了 SHA 就對不上，自動變回未審閱
    assert st["reviewed"] == any(r.get("blueprint_sha") == st["sha"] and r.get("date") for r in rv)
    html = (ROOT / "web" / "exam.template.html").read_text(encoding="utf-8")
    assert "const REVIEW=/*REVIEW*/" in html and "題目尚未經需求者審閱" in html


def test_exam_review_matches_weekly_exam_sha():
    """和週考成績記錄的 blueprint_sha 同一種算法（拿最近一次週考比對；沒考過就略過）"""
    files = sorted((ROOT / "data" / "exam").glob("20*-W[0-9][0-9].json"))
    if files:
        bp = json.loads(files[-1].read_text(encoding="utf-8")).get("blueprint_sha")
        if bp:
            assert bp == build_site.exam_review_state()["sha"]


# ---------- CR-050 ----------
def test_stale_watch_expected_day():
    sat = dt.date(2026, 12, 19)    # 週六早上 → 應該到週五 12/18
    tue = dt.date(2026, 12, 22)    # 週二 → 週一 12/21
    assert stale_watch.judge(dt.date(2026, 12, 18), sat, set(), True) == (False, dt.date(2026, 12, 18))
    assert stale_watch.judge(dt.date(2026, 12, 17), sat, set(), True)[0] is True
    assert stale_watch.judge(dt.date(2026, 12, 18), tue, set(), True)[0] is True
    # 週一休市 → 週二只要求到週五
    assert stale_watch.judge(dt.date(2026, 12, 18), tue, {dt.date(2026, 12, 21)}, True)[0] is False
    # 抓不到休市表 → 放寬一天
    assert stale_watch.judge(dt.date(2026, 12, 18), tue, set(), False)[0] is False
    assert stale_watch.judge(None, tue, set(), True)[0] is True


def test_stale_watch_reads_homepage_date():
    assert stale_watch.site_asof('const TW={"asof":"2026-12-18","dates":[]}') == dt.date(2026, 12, 18)
    assert stale_watch.site_asof("<html></html>") is None


def test_stale_watch_workflow_is_separate_from_daily_update():
    wf = (ROOT / ".github" / "workflows" / "stale-watch.yml").read_text(encoding="utf-8")
    assert "schedule" in wf and "workflow_run" not in wf   # 不靠每日更新觸發
    assert "python scripts/stale_watch.py" in wf and "build_site" not in wf
