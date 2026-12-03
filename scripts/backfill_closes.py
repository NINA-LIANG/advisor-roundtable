"""CR-033 一次性補資料：用 data-history 分支每天的 tw.json 快照，補出 data/closes.json（最近 20 個交易日收盤），
讓下一次每日更新一上線就有足夠天數算月均價。之後每天由 fetch_twse.py 自己累積，不需要再跑。
不改 data/tw.json：晨報、日誌與虛擬帳戶都是用當天那份算的，交給下一次每日更新一起重算。

用法：git fetch origin data-history && python scripts/backfill_closes.py FETCH_HEAD
快照只收錄成交值過門檻的股票，沒跑成每日更新的交易日也沒有快照，所以補出來的天數會比 20 少；
fetch_twse.py 有效天數滿 10 天才用自己的平均。
"""

import gzip
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_twse  # noqa: E402


def main(ref):
    names = subprocess.run(["git", "ls-tree", "-r", "--name-only", ref], capture_output=True, text=True, check=True).stdout.split()
    snaps = sorted(n for n in names if n.endswith("/tw.json.gz"))
    store = {}
    for name in snaps:
        raw = subprocess.run(["git", "show", f"{ref}:{name}"], capture_output=True, check=True).stdout
        d = json.loads(gzip.decompress(raw))
        rows = [{"Code": s["c"], "ClosingPrice": s["p"]} for s in d["stocks"] + d.get("etfs", [])]
        store = fetch_twse.update_closes(store, d["asof"], rows)
    tw = json.loads(fetch_twse.OUT.read_text(encoding="utf-8"))
    store = fetch_twse.update_closes(store, tw["asof"], [{"Code": s["c"], "ClosingPrice": s["p"]} for s in tw["stocks"] + tw["etfs"]])
    fixed = sum(1 for s in tw["stocks"] + tw["etfs"] if fetch_twse.moving_avg(store, s["c"]))
    fetch_twse.CLOSES.write_text(json.dumps(store, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"ok  收盤 {len(store['dates'])} 天（{store['dates'][0]}～{store['dates'][-1]}）、{len(store['c'])} 檔；"
          f"目前名單 {fixed} 檔可用近 20 日均價")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "origin/data-history")
