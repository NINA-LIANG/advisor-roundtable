"""CR-048：黃金樣本（tests/golden/opinions_expected.json）改變時要留核准紀錄。

用法（CI 的 pull_request 事件）：PR_BODY="..." python scripts/golden_guard.py <base-ref>
基準檔沒變 → 通過。基準檔變了 → tests/golden/核准紀錄.md 要多一列：版本號比 base 最後一列加一、變更單已登錄在
docs/變更紀錄.md、改變的判斷數等於實際差異筆數、理由不可空白或「待填理由」；PR 說明也要寫同一張 CR。
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = "tests/golden/opinions_expected.json"
RECORD = "tests/golden/核准紀錄.md"
LOG = "docs/變更紀錄.md"
KEYS = ("tech", "macro", "value", "mom", "quant", "div")


def show(base, path):
    r = subprocess.run(["git", "show", f"{base}:{path}"], cwd=ROOT, capture_output=True)
    return r.stdout.decode("utf-8") if r.returncode == 0 else None


def rows(md):
    out = []
    for line in (md or "").splitlines():
        if re.match(r"\| \d+ \|", line):
            out.append([c.strip() for c in line.strip().strip("|").split("|")])
    return out


def count_changes(old, new):
    """和 tests/test_golden_opinions.py 的 diff 同一種算法：每檔每位理專一筆、互評提醒一筆、新增或消失一筆"""
    n = 0
    for key in set(old) | set(new):
        a, b = old.get(key), new.get(key)
        if a == b:
            continue
        if a is None or b is None:
            n += 1
            continue
        n += sum(a[k] != b[k] for k in KEYS) + (a.get("alerts") != b.get("alerts"))
    return n


def problems(old_json, new_json, old_md, new_md, body, log_text):
    if old_json == new_json:
        return []
    old_rows, new_rows = rows(old_md), rows(new_md)
    if len(new_rows) <= len(old_rows):
        return [f"{EXPECTED} 改了，但 {RECORD} 沒有新的一列。請用 python tests/test_golden_opinions.py --update 更新（會自動加一列），再填變更單與理由。"]
    errs = []
    last = int(old_rows[-1][0]) if old_rows else 0
    row = new_rows[-1]
    ver, cr, n, reason = row[0], row[2], row[3], row[5]
    if int(ver) != last + 1:
        errs.append(f"{RECORD} 新的一列版本應為 {last + 1}，寫的是 {ver}。")
    if not re.fullmatch(r"CR-\d{3}", cr) or f"| {cr} |" not in (log_text or ""):
        errs.append(f"{RECORD} 新的一列變更單「{cr}」沒有登錄在 {LOG}。")
    elif cr not in (body or ""):
        errs.append(f"PR 說明沒有寫黃金樣本這次依據的 {cr}。")
    actual = count_changes(json.loads(old_json or "{}"), json.loads(new_json))
    if not n.split("（")[0].isdigit() or int(n.split("（")[0]) != actual:
        errs.append(f"{RECORD} 寫改變 {n} 筆，實際和上一版差 {actual} 筆。")
    if not reason or "待填" in reason:
        errs.append(f"{RECORD} 新的一列要寫理由（為什麼這些判斷應該改）。")
    return errs


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    new = lambda p: (ROOT / p).read_text(encoding="utf-8") if (ROOT / p).exists() else None
    errs = problems(show(base, EXPECTED), new(EXPECTED), show(base, RECORD), new(RECORD), os.environ.get("PR_BODY", ""), new(LOG))
    for e in errs:
        print(f"::error::{e}（CR-048）")
    if errs:
        sys.exit(1)
    print("ok  黃金樣本沒變，或改變已有核准紀錄")


if __name__ == "__main__":
    main()
