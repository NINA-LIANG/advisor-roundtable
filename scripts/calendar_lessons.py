"""CR-021：投資行事曆（含可訂閱的 calendar.ics）與理專教室每天一課。

行事曆參考德原觀音堂「法界觀音行事曆」：每週整理各地活動、詳情以原站公告為準。這裡整理三種日子：
  總經：央行理監事會、美國聯準會 FOMC（knowledge/calendar.zh.json，人工維護並附官方出處）
  財報：每月 10 日月營收、各季財報公布期限（依規則自動產生）
  除權息：data/dividends.json 的預告，只列 ETF 與晨報觀察清單（全部個股請看除權息行事曆頁）
每天一課參考觀音教室「四單元、每天一課」：課程內容全部取自入門教室的 knowledge/basics.zh.json，不另寫新說法。
"""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://nina-liang.github.io/advisor-roundtable/"
TPE = timezone(timedelta(hours=8))
HORIZON = 180   # 行事曆往後看幾天
COURSE_START = date(2026, 12, 1)   # 第 1 課的日子；之後每天換一課，上完再從頭


def _js(path, default=None):
    p = ROOT / path
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def events(today=None):
    """今天起 HORIZON 天內的事件：[{date, kind, title, src}]，依日期排序"""
    cal = _js("knowledge/calendar.zh.json")
    today = today or datetime.now(TPE).date()
    end = today + timedelta(days=HORIZON)
    out = [dict(e) for e in cal["events"] if today.isoformat() <= e["date"] <= end.isoformat()]
    for r in cal["rules"]:
        d = date(today.year, today.month, 1)
        while d <= end:
            if r["month"] in (None, d.month):
                try:
                    day = d.replace(day=r["day"])
                except ValueError:
                    day = None
                if day and today <= day <= end:
                    out.append({"date": day.isoformat(), "kind": r["kind"], "title": r["title"], "src": r["src"]})
            d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    watch = set(_js("knowledge/action_log.zh.json", {}).get("watchlist", []) or [])
    for r in _js("data/dividends.json", {"up": []})["up"]:
        d, code, name, mk, kind, cash, stock = r
        if not (today.isoformat() <= d <= end.isoformat()) or not (code.startswith("00") or code in watch):
            continue
        what = "除息" if kind == "息" else "除權" if kind == "權" else "除權息"
        amt = f"，現金股利 {cash:g} 元" if cash else ""
        out.append({"date": d, "kind": "除權息", "title": f"{code} {name} {what}{amt}", "src": f"{SITE}s/{code}.html"})
    return sorted(out, key=lambda e: (e["date"], e["kind"], e["title"]))


def ics(evts, stamp=None):
    """可訂閱的 iCalendar：全天事件、UID 固定（重抓不會重複），描述附出處"""
    stamp = stamp or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    esc = lambda s: s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    rows = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//advisor-roundtable//calendar//ZH-TW", "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH", "X-WR-CALNAME:理專圓桌投資行事曆", "X-WR-TIMEZONE:Asia/Taipei",
            "X-WR-CALDESC:月營收、財報期限、央行與聯準會利率決策、ETF 除權息。日期以官方公告為準，非投資建議。"]
    for e in evts:
        d = e["date"].replace("-", "")
        nxt = (date.fromisoformat(e["date"]) + timedelta(days=1)).strftime("%Y%m%d")
        uid = f"{d}-{sum(ord(c) * (i + 1) for i, c in enumerate(e['title'])) % 10**10}@advisor-roundtable"
        rows += ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{d}", f"DTEND;VALUE=DATE:{nxt}",
                 f"SUMMARY:{esc('【' + e['kind'] + '】' + e['title'])}", f"DESCRIPTION:{esc('出處：' + e['src'] + '（理專圓桌整理，日期以官方公告為準）')}",
                 f"URL:{e['src']}", "TRANSP:TRANSPARENT", "END:VEVENT"]
    rows.append("END:VCALENDAR")
    # RFC 5545：每行以 CRLF 結尾，超過 75 位元組要摺行
    out = []
    for r in rows:
        b = r.encode("utf-8")
        while len(b) > 75:
            cut = 75
            while (b[cut] & 0xC0) == 0x80:
                cut -= 1
            out.append(b[:cut].decode("utf-8"))
            b = b" " + b[cut:]
        out.append(b.decode("utf-8"))
    return "\r\n".join(out) + "\r\n"


def lessons():
    """四個單元的課程，全部取自 basics.zh.json；回傳 {units:[{t, d, items:[{n, code, t, d, say, who}]}], start}"""
    b = _js("knowledge/basics.zh.json")
    units = [
        ("第一單元：打好基本功", "開始投資前先想清楚的十件事", [(p["code"], p["t"], p["d"], p.get("say", ""), p.get("who", "")) for p in b["principles"]]),
        ("第二單元：開始的六個步驟", "從預備金到定期檢視，一步一步來", [(s["code"], s["t"], s["d"], "", "") for s in b["steps"]]),
        ("第三單元：看懂費用與破解迷思", "會吃掉報酬的成本，與常見的誤會", [(c["code"], f"{c['k']}：{c['v']}", c["d"], "", "") for c in b["costs"]]
         + [(m["code"], m["q"], m["a"], "", "") for m in b["myths"]]),
        ("第四單元：投資名詞", "新聞與報表常見的名詞，一天認識一個", [(t["code"], t["k"], t["d"], "", "") for t in b["terms"]]),
    ]
    n, out = 0, []
    for t, d, items in units:
        rows = []
        for code, title, body, say, who in items:
            n += 1
            rows.append({"n": n, "code": code, "t": title, "d": body, "say": say, "who": who})
        out.append({"t": t, "d": d, "items": rows})
    return {"start": COURSE_START.isoformat(), "total": n, "units": out}


def lesson_of(day, total):
    """某一天是第幾課（1 起算）：從 COURSE_START 每天往下一課，上完從頭"""
    return (day - COURSE_START).days % total + 1
