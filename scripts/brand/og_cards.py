"""CR-023 每頁專屬分享卡：列出每一張卡的檔名、圖示、標題與一句說明（給 render_og.mjs 截圖）

用法：python scripts/brand/og_cards.py | node scripts/brand/render_og.mjs
輸出到 web/og/*.jpg（1200×630）。頁面標題或說明改了才需要重跑；每日更新不會重產。
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_site as B  # noqa: E402

ICONS = {rel: (ic, t) for _, _, items in B.DRAWER for rel, ic, t in items}
ICONS["about.html"] = ("📖", "關於本站")
# CR-035 合併頁：每一頁的分享卡用自己的分頁名稱（例如「抓錯練習」），不用整組的導覽名稱
ICONS.update({rel: (ic, t) for _, items in B.TABS for rel, ic, t, _ in items})


EN_SUB = {"about.html": "Six fictional AI advisors judge Taiwan stocks and ETFs with fixed, open rules.",
          "charter.html": "Six principles the AI advisors must follow, and what comes first.",
          "exam.html": "A 20-question exam every Saturday. Judged by the rules, not by returns."}


def sub(desc, n=58):
    s = desc.split("。")[0] + "。"
    return s if len(s) <= n else s[: n - 1] + "…"


def cards():
    out = []
    for name, (title, desc) in B.META.items():
        if name in B.UNLISTED:
            continue
        ic, t = ICONS.get(name, ("✨", title.split("｜")[0]))
        if name == "index.html":
            ic, t = "✨", "理專圓桌"
        out.append({"file": B.og_name(name), "icon": ic, "title": t, "sub": sub(desc), "lang": "zh"})
    out.append({"file": "s", "icon": "📇", "title": "個股與 ETF 資料頁", "sub": "收盤、殖利率、本益比、財報、月營收、除權息與 ETF 持有，只放公開資料、不放理專看法。", "lang": "zh"})
    out.append({"file": "day", "icon": "🗓️", "title": "每日存檔", "sub": "六位 AI 理專每天的晨報、工作日誌與圓桌對話，一天一頁、寫過不改。", "lang": "zh"})
    for name, (title, desc) in B.EN.items():
        out.append({"file": B.og_name("en/" + name), "icon": {"about.html": "📖", "charter.html": "📜", "exam.html": "📝"}[name],
                    "title": title.split(" | ")[0], "sub": EN_SUB[name], "lang": "en"})
    return out


if __name__ == "__main__":
    print(json.dumps(cards(), ensure_ascii=False))
