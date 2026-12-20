"""CR-050：網站停更的獨立察覺。

ERR-003：網站停在 11/27，資料狀態頁卻顯示正常——因為檢查跟資料在同一條管線裡，管線停了，檢查也跟著停。
這支程式由另一個排程（.github/workflows/stale-watch.yml）每天固定時間執行，和每日更新完全分開：
不讀 repo 裡的資料，只打開「正式網站」首頁，讀出網站上的資料日，和「到現在應該已經更新到的交易日」比較。

應該更新到哪天：台北時間早上 10 點執行，前一個交易日（週一～五、扣掉證交所休市日）的收盤應該已經上線。
休市表抓不到時只看週末，並放寬一個交易日，避免國定假日誤報。

用法：python scripts/stale_watch.py [網址]       落後就結束碼 1，並把說明寫到 stale_report.md
"""
import datetime as dt
import json
import re
import sys
import urllib.request

SITE = "https://nina-liang.github.io/advisor-roundtable/"
HOLIDAYS = "https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule"
TPE = dt.timezone(dt.timedelta(hours=8))


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "advisor-roundtable-stale-watch"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def to_date(s):
    n = re.findall(r"\d+", str(s))
    if len(n) == 1 and len(n[0]) in (7, 8):
        s = n[0]
        y, m, d = int(s[:-4]), int(s[-4:-2]), int(s[-2:])
    elif len(n) == 3:
        y, m, d = map(int, n)
    else:
        return None
    return dt.date(y + 1911 if y < 1911 else y, m, d)


def closed_days(rows):
    out = set()
    for r in rows:
        day = to_date(r.get("Date") or r.get("日期") or "")
        text = f"{r.get('Name') or r.get('名稱') or ''}{r.get('Description') or r.get('說明') or ''}"
        if day and "交易" not in text:
            out.add(day)
    return out


def prev_trading_day(today, closed, back=1):
    """today 之前第 back 個交易日"""
    d, n = today, 0
    while n < back:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5 and d not in closed:
            n += 1
    return d


def site_asof(html):
    """首頁嵌入的台股資料 TW 的 asof（和冒煙測試同一個讀法）"""
    m = re.search(r'"asof":"(\d{4}-\d{2}-\d{2})"', html)
    return dt.date.fromisoformat(m.group(1)) if m else None


def judge(live, today, closed, have_holidays):
    """回傳 (是否落後, 應該到的日期)"""
    want = prev_trading_day(today, closed, 1 if have_holidays else 2)
    return (live is None or live < want), want


def main():
    url = next((a for a in sys.argv[1:] if a.startswith("http")), SITE)
    today = dt.datetime.now(TPE).date()
    try:
        closed, have = closed_days(json.loads(get(HOLIDAYS))), True
    except Exception as e:  # noqa: BLE001
        print(f"warn  抓不到休市表，只看週末並放寬一個交易日：{e}", file=sys.stderr)
        closed, have = set(), False
    try:
        live = site_asof(get(url))
        err = "" if live else "首頁找不到資料日"
    except Exception as e:  # noqa: BLE001
        live, err = None, f"打不開正式網站：{e}"
    late, want = judge(live, today, closed, have)
    msg = (f"## 網站資料可能停更了（CR-050 獨立檢查）\n\n正式網站 {url} 的資料日是 **{live or '讀不到'}**，"
           f"台北時間 {today} 早上應該至少更新到 **{want}**。{err}\n\n"
           "這個檢查不經過每日更新流程，所以每日更新整個沒跑（排程沒觸發、被停用）時也會發現。"
           "請到 Actions 看 daily-update 最近一次有沒有執行，必要時手動 Run workflow。") if late else \
          f"ok  正式網站資料日 {live}，應至少到 {want}"
    print(msg)
    if late:
        with open("stale_report.md", "w", encoding="utf-8") as f:
            f.write(msg + "\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
