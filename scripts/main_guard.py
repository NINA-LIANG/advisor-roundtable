"""CR-045：補上「直接改 main」的缺口。

機器閘門（scripts/core_guard.py）只在 PR 生效；用 Pages CMS 或 GitHub 網頁直接改 main 不會經過 PR，
個人 repo 的 Ruleset 又無法要求 PR（每日更新直推 main 會被擋）。所以改在每日更新發佈前檢查：

  從 SINCE（CR-045 生效日）起推到 main 的每一個提交，若
    - 不是機器人（每日更新、變更單自動核准）提交的，
    - 也不是 PR 合併（提交訊息有「(#數字)」或「Merge pull request #」），
    - 而且改到憲章核心（和 core_guard 同一份 CORE 清單），
    - 提交訊息又沒有寫 CR-nnn（且這張單要登錄在 docs/變更紀錄.md），
  就算違規：這一步失敗，daily-update 不發佈到 GitHub Pages（資料照常保存），由通知步驟開 Issue。

違規怎麼解除：查清楚後，在之後任何一個推到 main 的提交訊息（建議走 PR）寫「補登 <提交前 7 碼> CR-nnn」，
或把那個提交還原。補登的 CR 一樣要先登錄在變更紀錄。

用法：python scripts/main_guard.py            檢查 SINCE 之後的 main 歷史（需要完整的 git 歷史，checkout 用 fetch-depth: 0）
"""

import re
import subprocess
import sys

import core_guard

SINCE = "2026-12-20"
BOTS = {"daily-update-bot", "cr-approve-bot", "weekly-exam-bot", "github-actions[bot]", "github-actions"}
PR_MERGE = re.compile(r"\(#\d+\)|Merge pull request #\d+")
CR = re.compile(r"CR-\d{3}")
FIX = re.compile(r"補登\s+([0-9a-f]{7,40})\s+(CR-\d{3})")


def git(*args):
    return subprocess.run(["git", *args], cwd=core_guard.ROOT, capture_output=True, text=True).stdout


def commits(since=SINCE):
    """(sha, 作者, 完整訊息)，舊到新；只看 main 的第一父鏈（PR 合併算一個提交）"""
    out = git("log", "--first-parent", "--reverse", f"--since={since}", "--format=%H%x1f%an%x1f%B%x1e")
    rows = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\n")
        if not rec:
            continue
        sha, author, msg = rec.split("\x1f", 2)
        rows.append((sha, author, msg))
    return rows


def show(sha, path):
    r = subprocess.run(["git", "show", f"{sha}:{path}"], cwd=core_guard.ROOT, capture_output=True)
    return r.stdout.decode("utf-8") if r.returncode == 0 else None


def core_hits(sha):
    parent = git("rev-parse", f"{sha}^").strip()
    if not parent:
        return []
    return core_guard.changed_core(parent, read_old=show, read_new=lambda p: show(sha, p))


def violations(rows, hits_of=core_hits, log_text=""):
    """回傳 [(sha, 作者, 第一行訊息, 改到的核心)]"""
    fixed = {}
    for _, _, msg in rows:
        for short, cr in FIX.findall(msg):
            if cr in log_text:
                fixed[short] = cr
    bad = []
    for sha, author, msg in rows:
        if author in BOTS or PR_MERGE.search(msg):
            continue
        if any(sha.startswith(s) for s in fixed):
            continue
        ids = [i for i in CR.findall(msg) if i in log_text]
        if ids:
            continue
        hits = hits_of(sha)
        if hits:
            bad.append((sha, author, msg.splitlines()[0] if msg else "", hits))
    return bad


def main():
    log_text = core_guard.new_text(core_guard.LOG) or ""
    bad = violations(commits(), log_text=log_text)
    if not bad:
        print(f"ok  {SINCE} 之後沒有未附變更單、直接推到 main 的核心修改")
        return
    for sha, author, subject, hits in bad:
        print(f"::error::{sha[:7]}（{author}：{subject}）沒有經過 PR、改到核心：{'、'.join(hits)}，提交訊息也沒有登錄過的 CR 編號。"
              f"這次不發佈。查清楚後在之後的提交訊息寫「補登 {sha[:7]} CR-nnn」或還原這個提交（CR-045）。")
    sys.exit(1)


if __name__ == "__main__":
    main()
