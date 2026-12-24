"""需求者自算案例：預期值不是程式算的，而是需求者依規則文字在 Excel 裡自己算出來的
（thesis/site-changes/自算驗證練習_價值派三檔.xlsx，資料與黃金樣本同一份 2026-11-05 快照）。

六位理專都要有自算案例（需求者 2026-12-20 要求「六個理專都做驗證，不要只有一個」）：
另外五位的練習簿是 research/自算驗證/自算驗證練習_五位理專.xlsx（scripts/make_hand_workbook.py 產生，只有規則文字與原始資料）。
需求者在黃色格子算完後，把數字抄進下面 HAND 的 None；還是 None 的格子不比對，整檔都還沒算的會顯示 skipped。
2026-12-24 需求者傳回已填寫的練習簿（research/自算驗證/自算驗證練習_五位理專_已填寫_v2.xlsx），15 筆都已抄進 HAND，how 欄是練習簿「手算過程」那格（CR-041）。

和黃金樣本的差別：黃金樣本只能證明「和上次一樣」；這裡的預期值來自需求者，能證明「和需求者理解的規則一樣」。
新增案例時，每一筆都要附上手算過程（中位數、同業比），之後有人看到失敗訊息才知道錯在哪一步。
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "scripts" / "advisor_engine.mjs"

# (代號, 同業有本益比檔數, 採用的中位數, 同業比, 價值派分數, 規則參考價, 手算說明)
CASES = [
    ("2317", 18, 22.97, 0.689, 2, 272.97, "鴻海：15.82 ÷ 同業中位數 22.97 = 0.689，小於 0.7（邊界附近）→ +2"),
    ("2882", 18, 14.77, 0.886, 1, 101.10, "國泰金：13.09 ÷ 同業中位數 14.77 = 0.886，介於 0.7 與 0.9 → +1"),
    ("2207", 3, 20.82, 0.631, 2, 681.21, "和泰車：同業只有 3 檔（少於 5），改用全市場中位數 20.82；13.13 ÷ 20.82 = 0.631 → +2"),
]


@pytest.fixture(scope="module")
def results():
    stocks = json.loads((ROOT / "tests" / "golden" / "opinions_input.json").read_text(encoding="utf-8"))["stocks"]
    inp = {"dates": [{"date": "20261105", "light": "綠", "rate": 0, "pmi": 50.5, "stocks": stocks}]}
    out = subprocess.run(["node", str(ENGINE)], input=json.dumps(inp), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)["dates"][0]["results"]


@pytest.mark.parametrize("code,n,med,rel,score,cheap,how", CASES, ids=[c[0] for c in CASES])
def test_value_advisor_matches_hand_calculation(results, code, n, med, rel, score, cheap, how):
    r = results[code]["value"]
    why = " ".join(r["why"])
    assert f"{med:.1f} 倍" in why, f"{how}；網站用的中位數不同：{why}"
    assert r["s"] == score, f"{how}；網站給 {r['s']} 分"
    # 網站顯示到小數一位
    assert f"規則參考價 {cheap:.1f}" in r["entry"] or f"規則參考價為 <b>{cheap:.1f}</b>" in r["entry"], \
        f"{how}；規則參考價應約為 {cheap:.1f}，網站寫：{r['entry']}"


# ---------- 另外五位理專 ----------
# 每一筆：代號（總經派另有假設情境）、需求者在練習簿算出的答案（None＝還沒算）、手算說明（抄練習簿「手算過程」那格）
WORKBOOK = "research/自算驗證/自算驗證練習_五位理專.xlsx"
SCENARIOS = {"2330": ("綠", 0, 50.5), "1301": ("藍", -1, 48.0), "2412": ("紅", 1, 52.0)}  # 總經派三題的假設情境，和練習簿一致
HAND = {
    "tech": [  # ma3＝近三個月平均價、dev＝月線乖離（百分點）、score＝總分
        {"code": "2207", "ma3": 519.33, "dev": -0.19, "score": 2, "how": "近3月均=519.33, 乖離=-0.19%, 步1=1, 步2=1"},
        {"code": "2317", "ma3": 256.17, "dev": -4.28, "score": -1, "how": "近3月均=256.17, 乖離=-4.28%, 步1=-1, 步2=0"},
        {"code": "1301", "ma3": 63.70, "dev": -7.40, "score": 1, "how": "近3月均=63.70, 乖離=-7.40%, 步1=1, 步2=0"},
    ],
    "macro": [  # phase＝低迷／平穩／過熱、fav＝產業是否偏好（True/False）、score＝總分
        {"code": "2330", "phase": "平穩", "fav": True, "score": 1.5, "how": "燈號=綠燈(0), 階段=平穩, 步1=1, 步2=0, 步3=0.5"},
        {"code": "1301", "phase": "低迷", "fav": True, "score": 2, "how": "燈號=藍燈(-2), 階段=低迷, 步1=1, 步2=1, 步3=0.0"},
        {"code": "2412", "phase": "過熱", "fav": True, "score": 0, "how": "燈號=紅燈(2), 階段=過熱, 步1=1, 步2=-1, 步3=0.0"},
    ],
    "mom": [  # ret＝近 6 個月報酬（百分點）、hi＝一年最高價、dist＝距高點（百分點）、score、turn＝轉向價
        {"code": "2412", "ret": 23.35, "hi": 161.50, "dist": 0.00, "score": 2, "turn": 145.35, "how": "6M報酬=23.35%, 高點=161.50, 距高=0.00%, 步1=1, 步2=1"},
        {"code": "2454", "ret": 10.32, "hi": 5165.00, "dist": -33.01, "score": -1, "turn": 5165.00, "how": "6M報酬=10.32%, 高點=5165.00, 距高=-33.01%, 步1=0, 步2=-1"},
        {"code": "2207", "ret": 17.13, "hi": 563.98, "dist": -4.78, "score": 1, "turn": 507.58, "how": "6M報酬=17.13%, 高點=563.98, 距高=-4.78%, 步1=0, 步2=1"},
    ],
    "quant": [  # mu＝一年平均價、sd＝標準差（STDEV.P）、z、score、buy＝看好價（mu − sd）
        {"code": "6442", "mu": 1631.92, "sd": 367.68, "z": -1.53, "score": 2, "buy": 1264.25, "how": "均=1631.92, std_p=367.68, z=-1.53, PE=33.43"},
        {"code": "2308", "mu": 1571.80, "sd": 465.42, "z": -0.95, "score": 1, "buy": 1106.38, "how": "均=1571.80, std_p=465.42, z=-0.95, PE=36.64"},
        {"code": "2882", "mu": 83.91, "sd": 17.54, "z": 1.60, "score": -1, "buy": 66.37, "how": "均=83.91, std_p=17.54, z=1.60, PE=13.09"},
    ],
    "div": [  # score、p6＝殖利率剛好 6% 的價格（現價 × 殖利率 ÷ 6）
        {"code": "1102", "score": 2, "p6": 38.68, "how": "第②條；PE=10.19, 殖利率=6.23%, 6%價=38.68"},
        {"code": "2603", "score": 1, "p6": 257.70, "how": "第③條；PE=10.63, 殖利率=5.97%, 6%價=257.70"},
        {"code": "2207", "score": 0, "p6": 335.62, "how": "第④條；PE=13.13, 殖利率=3.75%, 6%價=335.62"},
    ],
}
PHASE_TEXT = {"低迷": "景氣不好", "平穩": "景氣平穩", "過熱": "景氣過熱"}


def _run(light, rate, pmi):
    stocks = json.loads((ROOT / "tests" / "golden" / "opinions_input.json").read_text(encoding="utf-8"))["stocks"]
    inp = {"dates": [{"date": "20261105", "light": light, "rate": rate, "pmi": pmi, "stocks": stocks}]}
    out = subprocess.run(["node", str(ENGINE)], input=json.dumps(inp), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)["dates"][0]["results"]


@pytest.fixture(scope="module")
def macro_results():
    return {code: _run(*sc)[code]["macro"] for code, sc in SCENARIOS.items()}


def _num(text):
    """網站字串裡的數字（去掉 HTML 標籤與千分位）"""
    return [float(x) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", re.sub(r"<[^>]+>", "", text).replace(",", ""))]


def _near(site, mine, rel=0.005, abs_=0.06):
    """網站只顯示到一位或兩位小數，差在四捨五入範圍內就算一樣"""
    return abs(site - mine) <= max(abs_, rel * abs(mine))


def _bold(entry):
    m = re.search(r"<b>([^<]+)</b>", entry)
    return float(m.group(1).replace(",", "")) if m else None


def _pending(case, keys):
    if all(case[k] is None for k in keys):
        pytest.skip(f"{case['code']}：等需求者在 {WORKBOOK} 算完")


def _ids(k):
    return [c["code"] for c in HAND[k]]


@pytest.mark.parametrize("case", HAND["tech"], ids=_ids("tech"))
def test_tech_matches_hand_calculation(results, case):
    _pending(case, ["ma3", "dev", "score"])
    r, how = results[case["code"]]["tech"], case["how"]
    if case["ma3"] is not None:
        site = _num(r["why"][0])[1]  # 「這個月的平均價 A 比近三個月平均 B …」
        assert _near(site, case["ma3"]), f"{how}；網站的近三個月平均是 {site}：{r['why'][0]}"
    if case["dev"] is not None:
        site = _num(r["metrics"]["月線乖離"])[0]
        assert _near(site, case["dev"], abs_=0.11), f"{how}；網站的月線乖離是 {r['metrics']['月線乖離']}"
    if case["score"] is not None:
        assert r["s"] == case["score"], f"{how}；網站給 {r['s']} 分：{' / '.join(r['why'])}"


@pytest.mark.parametrize("case", HAND["macro"], ids=_ids("macro"))
def test_macro_matches_hand_calculation(macro_results, case):
    _pending(case, ["phase", "fav", "score"])
    r, how = macro_results[case["code"]], case["how"]
    why = " ".join(r["why"])
    if case["phase"] is not None:
        assert PHASE_TEXT[case["phase"]] in r["why"][0], f"{how}；網站判斷的階段：{r['why'][0]}"
    if case["fav"] is not None:
        site_fav = "正是這個景氣階段偏好" in why
        assert site_fav == case["fav"], f"{how}；網站：{r['why'][1]}"
    if case["score"] is not None:
        assert r["s"] == case["score"], f"{how}；網站給 {r['s']} 分：{why}"


@pytest.mark.parametrize("case", HAND["mom"], ids=_ids("mom"))
def test_momentum_matches_hand_calculation(results, case):
    _pending(case, ["ret", "hi", "dist", "score", "turn"])
    r, how = results[case["code"]]["mom"], case["how"]
    if case["ret"] is not None:
        site = _num(r["metrics"]["6月報酬"])[0]
        assert _near(site, case["ret"], abs_=0.11), f"{how}；網站的近 6 個月報酬是 {r['metrics']['6月報酬']}"
    if case["dist"] is not None:
        site = _num(r["metrics"]["距高點"])[0]
        assert _near(site, case["dist"], abs_=0.11), f"{how}；網站的距高點是 {r['metrics']['距高點']}"
    if case["score"] is not None:
        assert r["s"] == case["score"], f"{how}；網站給 {r['s']} 分：{' / '.join(r['why'])}"
    if case["turn"] is not None:
        site = _bold(r["entry"])
        assert site is not None and _near(site, case["turn"]), f"{how}；網站的轉向價：{r['entry']}"
    if case["hi"] is not None and r["s"] <= 0:  # 總分 ≤ 0 時轉向價就是一年最高價
        site = _bold(r["entry"])
        assert site is not None and _near(site, case["hi"]), f"{how}；網站的一年最高價：{r['entry']}"


@pytest.mark.parametrize("case", HAND["quant"], ids=_ids("quant"))
def test_quant_matches_hand_calculation(results, case):
    _pending(case, ["mu", "sd", "z", "score", "buy"])
    r, how = results[case["code"]]["quant"], case["how"]
    if case["mu"] is not None:
        site = float(r["metrics"]["一年均值"].replace(",", ""))
        assert _near(site, case["mu"]), f"{how}；網站的一年平均價是 {r['metrics']['一年均值']}"
    if case["z"] is not None:
        site = float(r["metrics"]["z"])
        assert _near(site, case["z"], rel=0.01, abs_=0.011), f"{how}；網站的 z 分數是 {r['metrics']['z']}（標準差要用 STDEV.P）"
    if case["score"] is not None:
        assert r["s"] == case["score"], f"{how}；網站給 {r['s']} 分：{' / '.join(r['why'])}"
    buy = case["buy"] if case["buy"] is not None else (
        case["mu"] - case["sd"] if case["mu"] is not None and case["sd"] is not None else None)
    if buy is not None:
        site = _bold(r["entry"])
        assert site is not None and _near(site, buy), f"{how}；網站的看好價（平均 − 標準差）：{r['entry']}"


@pytest.mark.parametrize("case", HAND["div"], ids=_ids("div"))
def test_dividend_matches_hand_calculation(results, case):
    _pending(case, ["score", "p6"])
    r, how = results[case["code"]]["div"], case["how"]
    if case["score"] is not None:
        assert r["s"] == case["score"], f"{how}；網站給 {r['s']} 分：{' / '.join(r['why'])}"
    if case["p6"] is not None:
        site = _bold(r["entry"])
        assert site is not None and _near(site, case["p6"]), f"{how}；網站的 6% 價：{r['entry']}"


def test_every_advisor_has_hand_cases():
    """六位理專都要有自算案例；價值派在上面的 CASES，另外五位在 HAND"""
    assert CASES, "價值派沒有自算案例"
    assert set(HAND) == {"tech", "macro", "mom", "quant", "div"}
    assert all(len(v) >= 3 for v in HAND.values())
