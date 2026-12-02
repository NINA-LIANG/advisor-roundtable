"""CR-020 每日存檔：把晨報（morning_report.json）與理專辦公室（desk.json）裡每一天的內容另存成 data/archive/日期.json。

晨報與辦公室只保留最近 30 天；存檔每天一份、寫過就不再改（同一天重跑也不覆寫），網站用它產生每天一頁的永久網址。
用法：python scripts/archive_days.py   （每日更新在辦公室步驟之後執行）
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "data" / "archive"


def load(name):
    p = ROOT / "data" / name
    return {d["asof"]: d for d in json.loads(p.read_text(encoding="utf-8"))["days"]} if p.exists() else {}


def main():
    desk, rep = load("desk.json"), load("morning_report.json")
    DIR.mkdir(parents=True, exist_ok=True)
    new = []
    for day in sorted(set(desk) | set(rep)):
        out = DIR / f"{day}.json"
        if out.exists():
            continue
        out.write_text(json.dumps({"asof": day, "desk": desk.get(day), "report": rep.get(day)}, ensure_ascii=False,
                                  separators=(",", ":")), encoding="utf-8")
        new.append(day)
    days = sorted((p.stem for p in DIR.glob("????-??-??.json")), reverse=True)
    print(f"ok  data/archive/（新增 {len(new)} 天，共 {len(days)} 天）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
