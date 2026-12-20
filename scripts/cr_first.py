"""CR-044：新變更單要「先登錄編號、再施工」。

並行修改時曾兩次撞號（CR-025、CR-033 被重複使用後改號），12/02–12/03 也有 6 次解衝突集中在變更紀錄表。
所以規定：PR 裡新出現的 CR 編號，第一次被加進 docs/變更紀錄.md 的那個提交，只能改變更紀錄表本身
（先送一個只登錄編號的小提交，再開始改程式）。

另外檢查新登錄的單，最後三欄（需求來源、驗收條件、先紅後綠證據）有沒有填。

用法（CI 的 pull_request 事件）：python scripts/cr_first.py <base-ref> <head-sha>
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = "docs/變更紀錄.md"
ROW = re.compile(r"^\+\| (CR-\d{3}) \|", re.M)
ALLOWED = {LOG}


def git(*args):
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=ROOT, capture_output=True, text=True).stdout


def first_commits(base, head):
    """{新 CR: 第一次把它加進變更紀錄的提交}"""
    seen = {}
    for sha in git("log", "--reverse", "--no-merges", "--format=%H", f"{base}..{head}").split():
        for cr in ROW.findall(git("show", "--format=", sha, "--", LOG)):
            seen.setdefault(cr, sha)
    return seen


def problems(base, head, files_of=None, base_log=None, head_log=None):
    files_of = files_of or (lambda sha: set(git("show", "--format=", "--name-only", sha).split()))
    base_log = git("show", f"{base}:{LOG}") if base_log is None else base_log
    head_log = git("show", f"{head}:{LOG}") if head_log is None else head_log
    errs = []
    for cr, sha in first_commits(base, head).items():
        if f"| {cr} |" in base_log:
            continue
        extra = files_of(sha) - ALLOWED
        if extra:
            errs.append(f"{cr} 第一次登錄的提交 {sha[:7]} 同時改了 {'、'.join(sorted(extra))}。請先送一個只改 {LOG} 的提交登錄編號，再施工。")
        row = next((l for l in head_log.splitlines() if l.startswith(f"| {cr} |")), "")
        cells = [c.strip() for c in row.strip().strip("|").split(" | ")]
        if len(cells) < 12 or not all(cells[9:12]):
            errs.append(f"{cr} 的最後三欄（需求來源、驗收條件、先紅後綠證據）要填；不適用請寫「不適用」。")
    return errs


def main():
    base, head = sys.argv[1], sys.argv[2]
    errs = problems(base, head)
    for e in errs:
        print(f"::error::{e}（CR-044）")
    if errs:
        sys.exit(1)
    print("ok  新變更單都先登錄、欄位齊全")


if __name__ == "__main__":
    main()
