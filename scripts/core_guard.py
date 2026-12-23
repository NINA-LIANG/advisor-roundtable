"""理專憲章「不可變動的核心（實）」的機器閘門：PR 改到核心，就必須附上變更單編號（CR-nnn）。

憲章：資料來源與數字的計算方式、六位理專的權重與判斷條件、KYC 風險上限、免責與風險說明文字、
本憲章本身，任何修改都必須先修改需求書，經需求者核准並通過全部回歸測試後才能上線。
分級與柱子地圖見 docs/變更分級與柱子地圖.md；變更單總表見 docs/變更紀錄.md。

用法（CI 的 pull_request 事件）：PR_BODY="..." python scripts/core_guard.py <base-ref>
  - 比對 base 與目前工作目錄；改到下列 CORE 就檢查 PR 說明有沒有 CR-nnn，而且這張單要列在 docs/變更紀錄.md
  - 沒改到核心 → 通過（外層的畫面、文案、配色不需要變更單）
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CR = re.compile(r"CR-\d{3}")
LOG = "docs/變更紀錄.md"

# (名稱, 檔案或 glob, 片段起點, 片段終點)；起終點為 None 表示整個檔案。json 檔可用 "json:鍵" 只看某一段
CORE = [
    ("六位理專的規則與資料", "web/index.template.html", "// ---------- 台股資料", "const TABS="),
    ("理專互評條件", "web/index.template.html", "const REVIEWER=", "function health("),
    ("KYC 風險上限（首頁擋意見）", "web/index.template.html", "// 理專憲章第四條「守風險」", "function renderBlocked("),
    ("KYC 風險上限（模擬倉擋個股跟單與回測）", "web/sim.template.html", "// 理專憲章第四條「守風險」", "// 守風險：模擬倉結束"),
    ("KYC 風險上限（考場擋理專意見）", "web/lab.template.html", "// 理專憲章第四條「守風險」", "// 守風險：考場結束"),
    ("六位理專的背景與可用欄位", "knowledge/advisors.zh.json", None, None),
    ("KYC 風險屬性測驗與上限", "knowledge/insider.zh.json", "json:quiz", None),
    ("免責聲明", "scripts/build_site.py", "DISCLAIMER = (", "SITE_NAME ="),
    ("理專憲章", "web/charter.template.html", None, None),
    ("資料來源與數字計算", "scripts/fetch_*.py", None, None),
    ("資料品質與證交所比對", "scripts/validate_data.py", None, None),
    ("資料品質與證交所比對", "scripts/crosscheck_twse.py", None, None),
    ("機器閘門", "scripts/core_guard.py", None, None),
    ("機器閘門（直接改 main）", "scripts/main_guard.py", None, None),
    ("機器閘門（合併紀錄）", "scripts/merge_record.py", None, None),
    ("機器閘門（先登錄再施工）", "scripts/cr_first.py", None, None),
    ("機器閘門（黃金樣本核准）", "scripts/golden_guard.py", None, None),
    ("網站停更獨立檢查", "scripts/stale_watch.py", None, None),
    # CR-051 植入錯誤評估：突變運算子與抽樣方式寫進預註冊後就不能改
    ("植入錯誤評估產生器", "scripts/seed_faults.mjs", None, None),
    # CR-049 週考題型的需求者審閱紀錄：論文證據，改了要變更單
    ("理專週考：需求者審閱紀錄", "knowledge/exam/review.zh.json", None, None),
    ("每日動作紀錄與晨報", "scripts/action_log.mjs", None, None),
    ("每日動作紀錄與晨報（觀察清單）", "knowledge/action_log.zh.json", None, None),
    ("理專辦公室：日誌、互評對話與虛擬帳戶", "scripts/advisor_desk.mjs", None, None),
    ("理專辦公室：補記", "scripts/backfill_desk.mjs", None, None),
    # CR-034 互相監測：輪值審查班表與提醒條件、事後對帳的算法，改了會改變監測結果與論文資料
    ("互相監測：輪值審查", "web/index.template.html", "// ---------- 輪值審查（CR-034）", "// ---------- 輪值審查結束"),
    ("互相監測：事後對帳", "scripts/monitor_ledger.mjs", None, None),
    ("機器閘門", "tests/test_charter.py", None, None),
    ("機器閘門", ".github/workflows/*.yml", None, None),
    # CR-016 文件庫：論文實驗的治理條件，改了會改變研究設計
    ("文件庫：角色與權限", "knowledge/governance/roles.json", None, None),
    ("文件庫：分類與命名規則", "knowledge/governance/taxonomy.json", None, None),
    ("文件庫：目錄產生", "scripts/build_catalog.py", None, None),
    ("文件庫：目錄產生", "scripts/kb_text.py", None, None),
    ("文件庫：權限過濾與出處驗證閘門", "scripts/kb_gate.py", None, None),
    ("文件庫：實驗文件庫匯出", "scripts/export_corpus.py", None, None),
    # CR-057～CR-059 契約：授權清單、輸出與指令契約、發佈前檢查、凍結的實驗題庫與設定
    ("資料授權：可放進 AI 的來源", "knowledge/sources.json", None, None),
    ("輸出契約與指令契約", "knowledge/governance/contracts.json", None, None),
    ("發佈前契約檢查", "scripts/contracts.py", None, None),
    ("論文實驗：凍結題庫、版本鎖與設定", "knowledge/experiment/*.json", None, None),
    # CR-018 理專週考：題型與標準答案定稿後凍結，考官程式改了等於改評分標準
    ("理專週考：題型與標準答案", "knowledge/exam/blueprints.zh.json", None, None),
    ("理專週考：考官程式", "scripts/weekly_exam.mjs", None, None),
    ("理專週考：知識筆試出題與判分", "scripts/knowledge_exam.py", None, None),
    # CR-019 危機轉介：固定文字與專線，改一個字都算核心（參考德原觀音堂「實」層）
    ("危機轉介：固定文字與專線", "knowledge/crisis.zh.json", None, None),
    ("危機轉介：偵測與顯示", "web/_shared.js", "// CR-019 危機轉介", "// CR-019 分享"),
    # CR-020 子頁面：存檔頁與首頁同一套保守型遮蔽；存檔寫過不改
    ("KYC 風險上限（存檔頁擋個股）", "scripts/site_pages.py", "// 理專憲章第四條「守風險」", "// 守風險：存檔頁結束"),
    ("每日存檔", "scripts/archive_days.py", None, None),
    # CR-029 理專記憶：記什麼、怎麼濃縮與遺忘、學習筆記與自省提案的門檻，改了要變更單
    ("理專記憶", "scripts/advisor_memory.mjs", None, None),
    # CR-042 規則規格表：六位理專規則的需求本身，改了等於改需求
    ("六位理專規則規格表", "docs/規則規格表.md", None, None),
]

# CR-042：規格表凍結之後，改六位理專規則的 PR 必須同時改規格表（先改需求、再改程式）
RULE_SPEC = "docs/規則規格表.md"
RULE_PARTS = ("六位理專的規則與資料", "理專互評條件")
SPEC_EXEMPT = "規格表不變："   # 只改說明文字、不改判斷時，PR 說明寫「規格表不變：理由」


def part(text, start, end):
    if text is None or start is None:
        return text
    if start.startswith("json:"):
        try:
            return json.dumps(json.loads(text).get(start[5:]), ensure_ascii=False, sort_keys=True)
        except ValueError:
            return text
    i = text.find(start)
    if i < 0:
        return None
    j = text.find(end, i) if end else -1
    return text[i:j if j >= 0 else None]


def old_text(base, path):
    r = subprocess.run(["git", "show", f"{base}:{path}"], cwd=ROOT, capture_output=True)
    return r.stdout.decode("utf-8") if r.returncode == 0 else None


def new_text(path):
    p = ROOT / path
    return p.read_text(encoding="utf-8") if p.exists() else None


def paths(pattern, base):
    if "*" not in pattern:
        return [pattern]
    now = {str(p.relative_to(ROOT)) for p in ROOT.glob(pattern)}
    r = subprocess.run(["git", "ls-tree", "-r", "--name-only", base], cwd=ROOT, capture_output=True, text=True)
    was = {p for p in r.stdout.split() if Path(p).match(pattern)}
    return sorted(now | was)


def changed_core(base, read_old=old_text, read_new=new_text):
    hits = []
    for name, pattern, start, end in CORE:
        for path in paths(pattern, base):
            if part(read_old(base, path), start, end) != part(read_new(path), start, end):
                hits.append(f"{name}（{path}）")
    return list(dict.fromkeys(hits))


def spec_frozen(spec_text):
    """規格表文末「凍結紀錄」最後一列的需求者確認欄不是「待確認」就算已凍結"""
    if not spec_text or "## 凍結紀錄" not in spec_text:
        return False
    rows = [l for l in spec_text.split("## 凍結紀錄", 1)[1].splitlines() if l.startswith("| ") and not l.startswith("| 版本")]
    return bool(rows) and "待確認" not in rows[-1].strip().strip("|").split("|")[-1]


def spec_check(hits, body, spec_old, spec_new):
    """CR-042：規格表已凍結時，改到理專規則就要一起改規格表，或在 PR 說明寫「規格表不變：理由」"""
    if not spec_frozen(spec_old):
        return []
    if not any(h.startswith(RULE_PARTS) for h in hits):
        return []
    if spec_old != spec_new or SPEC_EXEMPT in (body or ""):
        return []
    return [f"這個 PR 改到六位理專的規則，但沒有修改 {RULE_SPEC}。依 CR-042，請先改規格表再改程式；"
            f"若只改說明文字、不改任何判斷，請在 PR 說明寫「{SPEC_EXEMPT}理由」。"]


def check(hits, body, log_text):
    """回傳錯誤訊息清單；空清單表示通過"""
    if not hits:
        return []
    ids = sorted(set(CR.findall(body or "")))
    if not ids:
        return [f"這個 PR 改到憲章的核心（實）：{'、'.join(hits)}。請先由需求者寫變更單，並在 PR 說明寫上 CR 編號（例如 CR-002）。"]
    missing = [i for i in ids if i not in (log_text or "")]
    if missing:
        return [f"PR 說明的 {'、'.join(missing)} 沒有列在 {LOG}，請先把變更單登錄到變更紀錄。"]
    return []


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    hits = changed_core(base)
    errs = check(hits, os.environ.get("PR_BODY", ""), new_text(LOG))
    errs += spec_check(hits, os.environ.get("PR_BODY", ""), old_text(base, RULE_SPEC), new_text(RULE_SPEC))
    for h in hits:
        print(f"core  {h}")
    if errs:
        for e in errs:
            print(f"::error::{e}")
        sys.exit(1)
    print("ok  沒有改到核心" if not hits else f"ok  改到核心，已附變更單 {'、'.join(sorted(set(CR.findall(os.environ.get('PR_BODY', '')))))}")


if __name__ == "__main__":
    main()
