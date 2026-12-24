"""產生「需求者自算驗證練習」Excel：另外五位理專各 3 檔（價值派王建明的 3 檔已在 tests/test_hand_cases.py）。

資料和黃金樣本同一份 2026-11-05 快照（tests/golden/opinions_input.json）。
練習簿只放規則文字與原始資料，黃色格子留給需求者自己算，不放程式算出的答案。
需求者算完後，把黃色格子的數字抄進 tests/test_hand_cases.py 對應的 CASES，測試才會開始比對。

用法：python scripts/make_hand_workbook.py  （需要 openpyxl；只在本機產生，CI 不跑）
"""
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "research" / "自算驗證" / "自算驗證練習_五位理專.xlsx"
STOCKS = {s["c"]: s for s in json.loads((ROOT / "tests" / "golden" / "opinions_input.json").read_text(encoding="utf-8"))["stocks"]}

IND = {"01": "水泥", "02": "食品", "03": "塑膠", "10": "鋼鐵", "12": "汽車", "15": "航運", "17": "金融保險", "18": "貿易百貨",
       "21": "化學", "22": "生技醫療", "23": "油電燃氣", "24": "半導體", "25": "電腦及週邊", "26": "光電", "27": "通信網路",
       "28": "電子零組件", "31": "其他電子"}

YELLOW = PatternFill("solid", fgColor="FFF2A8")
GREY = PatternFill("solid", fgColor="EEEEEE")
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=14)
THIN = Border(*(Side(style="thin", color="BBBBBB"),) * 4)
WRAP = Alignment(wrap_text=True, vertical="top")

# 每位理專：(工作表名, 標題, 規則文字, 案例, 每檔要給的資料, 請填的欄位[(名稱, 提示)])
SHEETS = [
    ("技術派", "📈 陳怡君（技術派）", [
        "資料：現價、本月平均價（證交所提供）、近 12 個月每月收盤價（第 1 個月最舊，第 12 個月最新）。",
        "近三個月平均價 ＝ 第 10、11、12 個月收盤價的平均。",
        "月線乖離 ＝ 現價 ÷ 本月平均價 − 1。",
        "第一步：本月平均價 ＞ 近三個月平均價 → +1（股價整體往上走）；否則 −1。",
        "第二步：乖離 ＞ +8% → −1（漲太多）；或者「第一步是往上走，而且乖離介於 −4% 與 +3% 之間（不含端點）」→ +1（回到月平均附近，是進場點）；其他情況 0。",
        "總分 ＝ 第一步 ＋ 第二步，最高 +2、最低 −2。",
    ], ["2207", "2317", "1301"], "price",
        [("近三個月平均價", "第 10～12 個月平均"), ("月線乖離（%）", "例如 −2.4"), ("第一步分數", "+1 或 −1"),
         ("第二步分數", "−1、0 或 +1"), ("總分", "−2～+2")]),
    ("總經派", "🌏 林思遠（總經派）", [
        "資料：國發會景氣燈號、央行利率方向（降息／不變／升息）、製造業 PMI、股票所屬產業。",
        "燈號分數：藍 −2、黃藍 −1、綠 0、黃紅 +1、紅 +2。燈號分數 ≤ −1 是「低迷」，≥ +1 是「過熱」，其他是「平穩」。",
        "各階段偏好的產業 —— 低迷：鋼鐵、塑膠、航運、水泥、化學、半導體、電子零組件；平穩：半導體、電腦及週邊、通信網路、電子零組件、金融保險、光電；過熱：食品、金融保險、油電燃氣、通信網路、生技醫療、貿易百貨。",
        "第一步：產業是這個階段偏好的 → +1；不是 → −1。",
        "第二步：降息 → +1；升息 → −1；不變 → 0。",
        "第三步：PMI ≥ 50 而且燈號分數 ≤ 0 → +0.5；其他情況 0。",
        "總分 ＝ 三步相加，最高 +2、最低 −2（可能出現 1.5、−0.5 這種半分）。",
        "注意：這三題的景氣情境是刻意設計的假設情境，不是 2026-11-05 當天的真實燈號。",
    ], [("2330", "綠", 0, 50.5), ("1301", "藍", -1, 48.0), ("2412", "紅", 1, 52.0)], "macro",
        [("景氣階段", "低迷／平穩／過熱"), ("產業是否偏好", "是／否"), ("總分", "−2～+2，可有 .5")]),
    ("動能派", "🚀 周以恆（動能派）", [
        "資料：現價、近 12 個月每月收盤價（第 1 個月最舊，第 12 個月最新）。",
        "近 6 個月報酬 ＝ 現價 ÷ 第 7 個月收盤價 − 1。",
        "一年最高價 ＝ 12 個月收盤價和現價之中最大的那個。距高點 ＝ 現價 ÷ 一年最高價 − 1（會是 0 或負數）。",
        "第一步：報酬 ＞ +150% → 0（漲太多不加分）；報酬 ＞ +20% → +1；報酬 ＜ −10% → −1；其他 0。",
        "第二步：距高點 ＞ −5% → +1（在高點附近）；距高點 ＜ −25% → −1（趨勢斷了）；其他 0。",
        "總分 ＝ 第一步 ＋ 第二步，最高 +2、最低 −2。",
        "轉向價：總分 ≥ +1 時是「一年最高價 × 0.9」（跌到這裡轉為不看好）；總分 ≤ 0 時是「一年最高價」（超過才轉為看好）。",
    ], ["2412", "2454", "2207"], "months",
        [("近 6 個月報酬（%）", "例如 +17.1"), ("一年最高價", ""), ("距高點（%）", "例如 −4.8"), ("總分", "−2～+2"),
         ("轉向價", "最高價×0.9 或 最高價")]),
    ("量化派", "🎲 張雅雯（量化派）", [
        "資料：現價、近 12 個月每月收盤價、本益比（空白代表近一年虧損或沒有資料）。",
        "一年平均價 ＝ 12 個月收盤價的平均。",
        "標準差 ＝ 12 個月收盤價的母體標準差（Excel 用 STDEV.P，除以 12；不要用 STDEV.S）。",
        "z 分數 ＝（現價 − 一年平均價）÷ 標準差。",
        "分數：z ＜ −1.5 而且公司有賺錢（本益比 ＞ 0）→ +2；否則 z ＜ −0.8 → +1；z ＞ +1.8 → −2；z ＞ +1 → −1；其他 0。（由上往下判斷，第一個符合的就是答案）",
        "看好價 ＝ 一年平均價 − 標準差（跌到這裡以下規則看好）。",
    ], ["6442", "2308", "2882"], "months_pe",
        [("一年平均價", ""), ("標準差", "STDEV.P"), ("z 分數", "小數兩位"), ("分數", "−2～+2"), ("看好價", "平均 − 標準差")]),
    ("存股派", "🍵 劉淑芬（存股派）", [
        "資料：現價、現金殖利率（%）、本益比（空白代表近一年虧損或沒有資料）。",
        "分數（由上往下判斷，第一個符合的就是答案）：",
        "① 公司近一年沒賺錢（本益比空白或 ≤ 0）→ −1。",
        "② 殖利率 ≥ 6% 而且本益比 ＜ 20 → +2。",
        "③ 殖利率 ≥ 4.5% → +1。",
        "④ 殖利率 ≥ 3% → 0。",
        "⑤ 其他（殖利率不到 3%）→ −1。",
        "另外：殖利率 ＞ 12% 時，分數最多只給 +1（配息可能不尋常）。",
        "6% 價 ＝ 現價 × 殖利率 ÷ 6（股價跌到這裡，殖利率剛好 6%）。",
    ], ["1102", "2603", "2207"], "div",
        [("落在第幾條", "①～⑤"), ("分數", "−2～+2"), ("6% 價", "現價×殖利率÷6")]),
]


def block(ws, row, case, kind, asks):
    if kind == "macro":
        code, light, rate, pmi = case
    else:
        code = case
    s = STOCKS[code]
    ws.cell(row, 1, f"{code} {s['n']}").font = Font(bold=True, size=12)
    row += 1
    data = [("現價", s["p"])]
    if kind == "price":
        data.append(("本月平均價", s["ma"]))
    if kind in ("price", "months", "months_pe"):
        data += [(f"第 {i + 1} 個月收盤", v) for i, v in enumerate(s["m"])]
    if kind == "months_pe" or kind == "div":
        data.append(("本益比", s.get("pe") if s.get("pe") else "（空白）"))
    if kind == "div":
        data.append(("現金殖利率（%）", s.get("dy") or 0))
    if kind == "macro":
        data = [("景氣燈號", f"{light}燈"), ("央行利率方向", {-1: "降息", 0: "不變", 1: "升息"}[rate]), ("製造業 PMI", pmi),
                ("產業", f"{IND.get(s['i'], s['i'])}（代碼 {s['i']}）")]
    for k, v in data:
        ws.cell(row, 1, k).fill = GREY
        ws.cell(row, 2, v)
        for c in (1, 2):
            ws.cell(row, c).border = THIN
        row += 1
    ws.cell(row, 1, "↓ 請妳算（填在黃色格子）").font = BOLD
    row += 1
    for k, hint in asks:
        ws.cell(row, 1, k).font = BOLD
        ws.cell(row, 2).fill = YELLOW
        ws.cell(row, 3, hint).font = Font(color="888888")
        for c in (1, 2):
            ws.cell(row, c).border = THIN
        row += 1
    ws.cell(row, 1, "手算過程（自由寫）").font = BOLD
    ws.cell(row, 2).fill = YELLOW
    ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=4)
    return row + 2


def main():
    wb = Workbook()
    ws = wb.active
    ws.title = "說明"
    lines = [
        ("需求者自算驗證練習：另外五位理專", TITLE),
        ("價值派王建明已經做過 3 檔（tests/test_hand_cases.py）。這本練習簿是另外五位理專，每位 3 檔。", None),
        ("資料：和黃金樣本同一份 2026-11-05 證交所快照。總經派的景氣情境是假設的，為了讓三題走到不同的分支。", None),
        ("做法：每張工作表上方是規則文字，下面每檔股票一塊。灰色是原始資料，黃色格子請妳自己算（可以直接在格子裡寫 Excel 公式）。", None),
        ("請只依照規則文字算，不要去網站上看理專給幾分，這樣才能證明「網站和妳理解的規則一樣」。", None),
        ("百分比請填成百分點，例如 −2.4% 就填 −2.4；價格與 z 分數保留兩位小數即可。", None),
        ("算完之後把這個檔案傳回對話。Claude 會把黃色格子抄進測試，之後網站規則只要和妳算的不一樣，CI 就會變紅。", None),
        ("如果測試和妳的答案對不上，不一定是網站錯：也可能是規則文字寫得不夠清楚。兩種都是有用的發現，會開變更單處理。", None),
    ]
    for i, (t, f) in enumerate(lines, 1):
        c = ws.cell(i, 1, t)
        c.alignment = WRAP
        if f:
            c.font = f
    ws.column_dimensions["A"].width = 110
    for name, title, rules, cases, kind, asks in SHEETS:
        ws = wb.create_sheet(name)
        ws.column_dimensions["A"].width = 22
        ws.column_dimensions["B"].width = 16
        ws.column_dimensions["C"].width = 26
        ws.column_dimensions["D"].width = 40
        ws.cell(1, 1, title + "：規則文字").font = TITLE
        row = 2
        for r in rules:
            ws.cell(row, 1, r).alignment = Alignment(wrap_text=False)
            row += 1
        row += 1
        for case in cases:
            row = block(ws, row, case, kind, asks)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
