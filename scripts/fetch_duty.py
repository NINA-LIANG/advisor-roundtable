"""CR-019 值勤紀錄：從 GitHub Actions 讀最近 14 天每個排程跑了什麼、幾點跑、成功或失敗，寫到 data/duty.json。

參考德原觀音堂「AI 觀音志工今天做什麼」：每一個崗位的時間、名稱與狀態都公開。
只讀 Actions 的執行紀錄（公開 repo 本來就看得到），不讀任何秘密或日誌內容。

用法：GITHUB_TOKEN=... python scripts/fetch_duty.py   （沒有 token 也能跑，GitHub 匿名每小時 60 次）
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from net import fetch  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "duty.json"
REPO = os.environ.get("GITHUB_REPOSITORY", "NINA-LIANG/advisor-roundtable")
TPE = timezone(timedelta(hours=8))
KEEP_DAYS = 14
# 每個 workflow 在值勤表上的崗位名稱與說明（沒列到的照 workflow 名稱顯示）
POSTS = {
    "daily-update": ("每日更新", "抓證交所收盤、銀行利率、財報與除權息，寫晨報與理專日誌，重建並發佈網站"),
    "smoke": ("上線巡檢", "用真的瀏覽器打開網站每一頁（手機與電腦），確認沒壞"),
    "weekly-exam": ("理專週考", "幫六位理專各考 20 題，改考卷、公布成績"),
    "ci": ("程式檢查", "每次修改都跑測試、檢查核心變更有沒有附變更單"),
    "build-experiment": ("實驗題庫", "重建論文實驗的題庫"),
    "probe-rates": ("利率測試", "測試央行利率網站的查詢方式"),
}
EVENTS = {"schedule": "排程", "workflow_dispatch": "手動", "push": "合併後", "pull_request": "修改提案",
          "workflow_run": "接續", "repository_dispatch": "接續"}


def tpe(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(TPE)


def row(r):
    start, end = tpe(r["run_started_at"]), tpe(r["updated_at"])
    post, what = POSTS.get(r["name"], (r["name"], ""))
    state = r["conclusion"] or r["status"]   # 還在跑的沒有 conclusion
    return {"date": start.strftime("%Y-%m-%d"), "t": start.strftime("%H:%M"), "post": post, "what": what,
            "ev": EVENTS.get(r["event"], r["event"]), "state": state,
            "min": max(0, round((end - start).total_seconds() / 60)) if r["status"] == "completed" else None,
            "url": r["html_url"]}


def runs(since):
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})}
    out = []
    for page in range(1, 11):
        url = f"https://api.github.com/repos/{REPO}/actions/runs?per_page=100&page={page}&created=%3E%3D{since}"
        batch = json.loads(fetch(url, headers=headers))["workflow_runs"]
        out += batch
        if len(batch) < 100:
            break
    return out


def build(raw, today):
    rows = sorted((row(r) for r in raw), key=lambda x: (x["date"], x["t"]), reverse=True)
    days = {}
    for x in rows:
        days.setdefault(x["date"], []).append(x)
    return {"asof": today, "generated": datetime.now(TPE).strftime("%Y-%m-%d %H:%M"), "keep_days": KEEP_DAYS,
            "posts": [{"post": p, "what": w} for p, w in POSTS.values()],
            "days": [{"date": d, "runs": v} for d, v in days.items()]}


def main():
    now = datetime.now(TPE)
    since = (now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    try:
        data = build(runs(since), now.strftime("%Y-%m-%d"))
    except Exception as e:  # 讀不到就沿用上一份，不讓網站更新失敗
        print(f"讀不到 Actions 執行紀錄，沿用上一份：{e}", file=sys.stderr)
        return 1
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(len(d["runs"]) for d in data["days"])
    print(f"ok  data/duty.json（{len(data['days'])} 天、{n} 次執行）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
