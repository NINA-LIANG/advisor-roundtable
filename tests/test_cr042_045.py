"""CR-042～CR-045：觀察期前的治理補強（規則規格表、合併紀錄、先登錄再施工、直接改 main 的檢查）"""
import re
from pathlib import Path

import core_guard
import cr_approve
import cr_first
import main_guard
import merge_record

ROOT = Path(core_guard.ROOT)
SPEC = (ROOT / "docs" / "規則規格表.md").read_text(encoding="utf-8")
TPL = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")


# ---------- CR-042 規則規格表 ----------
def test_spec_has_one_section_per_advisor_and_common_rules():
    for name in ("陳怡君", "林思遠", "王建明", "周以恆", "張雅雯", "劉淑芬"):
        assert re.search(rf"^## .*{name}", SPEC, re.M), name
    assert "偶數時取中間兩筆的平均" in SPEC and "母體標準差" in SPEC


def test_spec_covers_every_threshold_in_the_rules():
    """程式裡每個判斷門檻都要在規格表出現（只檢查數字，避免規格表漏寫）"""
    for t in ("0.08", "−0.04", "0.03", "0.7", "0.9", "1.2", "1.6", "0.8", "1.5", "0.2", "−0.1", "−0.05", "−0.25",
              "−1.5", "−0.8", "1.8", "4.5", "12", "0.12", "20", "50", "+0.5", "3000 萬", "1 億"):
        assert t in SPEC, t


V1 = "| 1.0 | 2026-12-28 | 需求者逐條決定 6 處（1A 2A 3A 4A 5A 6A），決定與理由照原文寫入；CR-064 | 梁瑜庭 2026-12-28 |"
DRAFT = "\n".join(l for l in SPEC.splitlines() if not re.match(r"\| \d+\.\d+ \| 20\d\d-", l))  # 拿掉 1.0 以後的凍結列


def test_spec_frozen_by_requester_cr064():
    """CR-064：需求者 2026-12-24 決定 6 處、凍結日 2026-12-28；草稿列仍保留"""
    assert core_guard.spec_frozen(SPEC)
    assert V1 in SPEC and "| 草稿 | 2026-12-20 |" in SPEC
    assert "⚠ 待需求者決定：" not in SPEC


def test_spec_starts_as_draft_so_guard_is_not_enforced_yet():
    assert not core_guard.spec_frozen(DRAFT)
    frozen = DRAFT.replace("| 草稿 | 2026-12-20 | AI 依 2026-12-19 程式碼整理，標出 6 處待決定 | 待確認 |",
                          "| 草稿 | 2026-12-20 | AI 整理 | 待確認 |\n| v1 | 2027-01-10 | 需求者逐條確認 | 梁瑜庭 2027-01-10 |")
    assert core_guard.spec_frozen(frozen)


def test_frozen_spec_requires_spec_change_with_rule_change():
    frozen = DRAFT + "\n| v1 | 2027-01-10 | 確認 | 梁瑜庭 |\n"
    rule = ["六位理專的規則與資料（web/index.template.html）"]
    assert core_guard.spec_check(rule, "CR-099", frozen, frozen)            # 只改程式 → 擋
    assert core_guard.spec_check(rule, "CR-099", frozen, frozen + "改") == []  # 一起改規格表 → 過
    assert core_guard.spec_check(rule, "規格表不變：只改說明文字", frozen, frozen) == []
    assert core_guard.spec_check(["免責聲明（scripts/build_site.py）"], "", frozen, frozen) == []
    assert core_guard.spec_check(rule, "", DRAFT, DRAFT) == []              # 草稿期不擋


def test_spec_is_core():
    assert any(p == "docs/規則規格表.md" for _, p, *_ in core_guard.CORE)


# ---------- CR-043 合併紀錄 ----------
def test_template_has_all_fields():
    for k in merge_record.REQUESTER + merge_record.AUTHOR:
        assert f"- {k}：" in TPL, k


def test_blank_template_fails_and_filled_passes():
    req, _ = merge_record.missing(TPL)
    assert req == merge_record.REQUESTER   # 註解提示不算有填
    filled = TPL
    for k in merge_record.REQUESTER:
        filled = re.sub(rf"- {re.escape(k)}：.*", f"- {k}：無", filled)
    assert merge_record.missing(filled)[0] == []


# ---------- CR-044 先登錄再施工 ----------
def test_cr_first_flags_code_in_registering_commit(monkeypatch):
    monkeypatch.setattr(cr_first, "first_commits", lambda b, h: {"CR-099": "abc1234"})
    row = "| CR-099 | d | p | t | b | l | x | 待核准 | — | 誰 | 驗收 | 不適用 |"
    ok = cr_first.problems("b", "h", files_of=lambda s: {"docs/變更紀錄.md"}, base_log="", head_log=row)
    bad = cr_first.problems("b", "h", files_of=lambda s: {"docs/變更紀錄.md", "web/index.template.html"}, base_log="", head_log=row)
    empty = cr_first.problems("b", "h", files_of=lambda s: {"docs/變更紀錄.md"}, base_log="",
                              head_log="| CR-099 | d | p | t | b | l | x | 待核准 | — |  |  |  |")
    assert ok == [] and "只改" in bad[0] and "最後三欄" in empty[0]
    # 已經在 base 的單不檢查
    assert cr_first.problems("b", "h", files_of=lambda s: {"x"}, base_log=row, head_log=row) == []


def test_change_log_has_twelve_columns_and_new_rows_filled():
    log = (ROOT / "docs" / "變更紀錄.md").read_text(encoding="utf-8")
    for line in log.splitlines():
        if line.startswith("| CR-"):
            cells = line.strip().strip("|").split(" | ")
            assert len(cells) == 12, line[:20]
            if int(cells[0][3:]) >= 42:
                assert all(c.strip() and "未記錄" not in c for c in cells[9:12]), cells[0]


def test_cr_approve_handles_twelve_columns():
    row = "| CR-099 | d | p | t | b | l | 梁瑜庭 | 待核准 | — | 誰 | 驗收 | 不適用 |"
    text, changed = cr_approve.approve(row, {"CR-099"}, "90", "2027-01-01")
    assert changed == ["CR-099"] and "| 已核准 | #90 | 誰 | 驗收 | 不適用 |" in text


# ---------- CR-045 直接改 main ----------
def test_main_guard_flags_only_unreviewed_core_pushes():
    log = "| CR-042 |"
    hits = lambda sha: ["六位理專的規則與資料（web/index.template.html）"] if sha.startswith("c") else []
    rows = [
        ("c111111aaaa", "NINA-LIANG", "直接改理專門檻"),                 # 違規
        ("c222222aaaa", "NINA-LIANG", "Merge pull request #90 from x"),  # PR 合併
        ("c333333aaaa", "daily-update-bot", "data: 2027-01-02"),         # 機器人
        ("c444444aaaa", "NINA-LIANG", "依 CR-042 改規格"),               # 有登錄過的 CR
        ("c555555aaaa", "NINA-LIANG", "依 CR-777 改"),                   # CR 沒登錄 → 違規
        ("e666666aaaa", "NINA-LIANG", "改配色"),                         # 沒改核心
    ]
    bad = [b[0][:7] for b in main_guard.violations(rows, hits_of=hits, log_text=log)]
    assert bad == ["c111111", "c555555"]
    fixed = rows + [("f777777aaaa", "NINA-LIANG", "Merge pull request #91\n\n補登 c111111 CR-042")]
    assert [b[0][:7] for b in main_guard.violations(fixed, hits_of=hits, log_text=log)] == ["c555555"]


def test_daily_update_skips_deploy_when_guard_fails():
    wf = (ROOT / ".github" / "workflows" / "daily-update.yml").read_text(encoding="utf-8")
    assert "python scripts/main_guard.py" in wf and "fetch-depth: 0" in wf
    assert wf.count("if: steps.mainguard.outcome != 'failure'") == 3
