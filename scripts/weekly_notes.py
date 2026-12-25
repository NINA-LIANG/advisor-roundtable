"""CR-022 理專週觀察：參考德原觀音堂「原生數位大德」每週觀察志工的修學狀況，
把每日存檔（data/archive/）依週整理成六位理專各一段的週記：工作幾天、前三名換了幾次、
提醒別人幾次、被提醒幾次（被提醒只記錄、不改分數），以及當週週考成績。

只數次數，不寫任何股票代號或名稱，保守型使用者也能看；不比報酬、不排名（憲章「模擬倉的定位」）。
"""

import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDER = ["tech", "macro", "value", "mom", "quant", "div"]


def week_of(day):
    y, w, _ = date.fromisoformat(day).isocalendar()
    return f"{y}-W{w:02d}"


def weeks(limit=12):
    days = sorted((ROOT / "data" / "archive").glob("????-??-??.json"))
    exams = {}
    ex_dir = ROOT / "data" / "exam"
    idx = json.loads((ex_dir / "index.json").read_text(encoding="utf-8")) if (ex_dir / "index.json").exists() else {"weeks": []}
    for w in idx.get("weeks", []):
        p = ex_dir / f"{w['week']}.json"
        if p.exists():
            exams[w["week"]] = json.loads(p.read_text(encoding="utf-8"))
    by = {}
    for p in days:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("desk"):
            by.setdefault(week_of(d["asof"]), []).append(d["desk"])
    out = []
    for wk in sorted(by, reverse=True)[:limit]:
        ds = sorted(by[wk], key=lambda x: x["asof"])
        adv = {}
        for k in ORDER:
            tops = [tuple(x["journals"][k]["top"]) for x in ds if k in x.get("journals", {})]
            name = next((x["journals"][k]["name"] for x in ds if k in x.get("journals", {})), k)
            talks = [t for x in ds for t in x.get("talks", [])]
            adv[k] = {"name": name, "days": len(tops),
                      "changes": sum(1 for a, b in zip(tops, tops[1:]) if a != b),
                      "gave": sum(1 for t in talks if t.get("by") == k),
                      "got": sum(1 for t in talks if t.get("on") == k),
                      "agree": sum(1 for t in talks if t.get("on") == k and t.get("agree")),
                      "worry": sum(len(x["journals"][k]["lines"].get("worry", [])) for x in ds if k in x.get("journals", {}))}
        ex = exams.get(wk)
        if ex:
            for k, r in (ex.get("results") or ex.get("advisors") or {}).items():
                if k in adv and isinstance(r, dict):
                    adv[k]["exam"] = r.get("pro_score", r.get("score"))  # CR-030 三科制之後叫 pro_score
        out.append({"week": wk, "from": ds[0]["asof"], "to": ds[-1]["asof"], "n": len(ds), "adv": adv})
    return out


def sentence(a):
    s = f"這週上班 {a['days']} 天，前三名換了 {a['changes']} 次；提醒別人 {a['gave']} 次，被提醒 {a['got']} 次"
    s += (f"（其中 {a['agree']} 次兩人看法其實相同）" if a["agree"] else "") + ("，被提醒時照規則記下、分數不改。" if a["got"] else "。")
    s += f"日誌裡寫了 {a['worry']} 次自己的盲點。"
    if a.get("exam") is not None:
        s += f"週考 {a['exam']} 分。"
    return s
