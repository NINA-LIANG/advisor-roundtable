"""CR-037：PR 合併到 main 後，自動把 PR 說明裡提到、狀態還是「待核准」的變更單改成已核准並填上 PR 編號

以前每合併一張單，都要再開一個 PR 補改變更紀錄（#63、#67、#70、#74…）。改成由 .github/workflows/cr-approve.yml 在合併後執行：
  PR_BODY="..." PR_TITLE="..." python scripts/cr_approve.py 75 2026-12-08
只動「待核准」的列：決定者與決定欄後面加「；日期 合併 #PR 核准」、狀態改「已核准」、PR 欄填 #PR。
已經是已核准、已退回或其他狀態的列不動；PR 說明沒提到任何待核准的單就什麼都不改。
"""

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "變更紀錄.md"
COLS = ["編號", "提出日期", "提出者", "變更內容", "憲章依據", "等級", "決定者與決定", "狀態", "PR"]
EXTRA = ["需求來源（誰、何時、為何）", "驗收條件", "先紅後綠證據"]   # CR-044 加在最後三欄


def approve(text, crs, pr, date):
    """回傳 (新內容, 改到的變更單編號)"""
    changed, out = [], []
    for line in text.split("\n"):
        m = re.match(r"\| (CR-\d{3}) \|", line)
        if m and m.group(1) in crs:
            cells = line.strip().strip("|").split(" | ")
            if len(cells) in (len(COLS), len(COLS) + len(EXTRA)) and cells[7].strip() == "待核准":
                cells[6] = f"{cells[6].strip()}；{date} 合併 #{pr} 核准"
                cells[7] = "已核准"
                cells[8] = f"#{pr}"
                line = "| " + " | ".join(c.strip() for c in cells) + " |"
                changed.append(m.group(1))
        out.append(line)
    return "\n".join(out), changed


def main():
    pr, date = sys.argv[1], sys.argv[2]
    crs = set(re.findall(r"CR-\d{3}", os.environ.get("PR_TITLE", "") + "\n" + os.environ.get("PR_BODY", "")))
    text, changed = approve(LOG.read_text(encoding="utf-8"), crs, pr, date)
    if changed:
        LOG.write_text(text, encoding="utf-8")
    print("改成已核准：" + ("、".join(changed) if changed else "（沒有）"))


if __name__ == "__main__":
    main()
