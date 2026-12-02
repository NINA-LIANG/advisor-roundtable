"""CR-021：投資行事曆（calendar.ics）與每天一課"""
import json
from datetime import date

import build_site
import calendar_lessons as cl


def test_events_have_sources_and_monthly_revenue_rule():
    ev = cl.events(date(2026, 12, 2))
    assert ev == sorted(ev, key=lambda e: (e["date"], e["kind"], e["title"]))
    assert all(e["src"].startswith("https://") for e in ev)
    assert {"date": "2026-12-10", "kind": "財報", "title": "上市櫃公司上個月營收公布期限", "src": "https://mops.twse.com.tw/"} in ev
    assert any(e["date"] == "2026-12-17" and "央行理監事會" in e["title"] for e in ev)
    assert all(e["kind"] != "除權息" or e["title"][:2] == "00" or e["title"].split()[0] in
               json.loads((cl.ROOT / "knowledge" / "action_log.zh.json").read_text(encoding="utf-8"))["watchlist"] for e in ev)


def test_ics_is_valid_and_stable():
    ev = cl.events(date(2026, 12, 2))
    a, b = cl.ics(ev, "20261202T000000Z"), cl.ics(ev, "20261202T000000Z")
    assert a == b and a.startswith("BEGIN:VCALENDAR\r\n") and a.endswith("END:VCALENDAR\r\n")
    assert a.count("BEGIN:VEVENT") == len(ev)
    assert all(len(line.encode()) <= 75 for line in a.split("\r\n"))
    uids = [l for l in a.split("\r\n") if l.startswith("UID:")]
    assert len(uids) == len(set(uids))


def test_lessons_come_from_basics_and_rotate_daily():
    c = cl.lessons()
    b = json.loads((cl.ROOT / "knowledge" / "basics.zh.json").read_text(encoding="utf-8"))
    codes = {x["code"] for k in ("principles", "steps", "costs", "myths", "terms") for x in b[k]}
    items = [x for u in c["units"] for x in u["items"]]
    assert len(c["units"]) == 4 and c["total"] == len(items) == len(codes)
    assert {x["code"] for x in items} == codes and [x["n"] for x in items] == list(range(1, c["total"] + 1))
    assert cl.lesson_of(cl.COURSE_START, c["total"]) == 1
    assert cl.lesson_of(date(2026, 12, 2), c["total"]) == 2


def test_pages_build():
    out, _ = build_site.pages()
    assert "/*CALENDAR*/" not in out["calendar.html"] and "calendar.ics" in out["calendar.html"]
    assert "/*LESSONS*/" not in out["class.html"]
    assert build_site.SITE_URL + "class.html" in out["learn.html"] and build_site.SITE_URL + "calendar.html" in out["market.html"]
