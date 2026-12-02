"""理專週考第一科「知識筆試」（CR-028）：每週從文件庫自動出題，讓 AI 理專只看自己有權讀的段落作答，再過出處閘門判分。

為什麼這樣考：週考的目的是證明六位理專「有專業知識」。標準答案不能來自理專自己的規則（那是自己考自己），
所以這一科的題目與答案全部從文件庫（knowledge/governance/catalog.json）的段落機械式產生：
  - 名詞題：把名詞解釋裡的名詞遮掉，選出被遮掉的是哪個名詞；或反過來，給名詞選出正確解釋；
  - 概念卡題：自己流派的三張概念卡，各考「這是哪個概念」與「這個概念怎麼用」；
  - 計算題：手續費、證交稅、殖利率、本益比、補充保費，數字隨機、公式取自段落原文；
  - 迷思、投資原則、入門步驟、法規底線：給標題選出段落說的內容。
每題出完都自我檢查：正確選項必須逐字出自來源段落（或依段落裡的公式算出），四個選項不得重複，題幹不得洩漏答案；
檢查不過的題目丟掉重出。

作答的是 AI 理專：GitHub Models（GitHub Actions 內建、免費額度），角色＝業務分區人員、分區＝該理專。
系統先用 kb_gate.allowed_units() 篩出有權讀的段落，再挑和題目最像的 5 段交給模型；模型要回答選項並附段落代號。
計分＝答對「而且」出處閘門 kb_gate.gate() 放行（引用的段落確實是這次取回、有權讀的）。兩種都記：原始答對與過閘答對。
沒有權杖、額度用完或連線失敗時，該理專本週記「缺考」，不記 0 分。

用法：python scripts/knowledge_exam.py [--week 2026-W49] [--out data/exam] [--mock oracle|blank|nocite|wrong] [--dry]
  --mock 不連網，用假的作答者（測試用）：oracle＝照答案作答並引用來源；nocite＝答對但不附代號；wrong＝全答錯；blank＝缺考。
"""
import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kb_gate  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KEYS = ["tech", "macro", "value", "mom", "quant", "div"]
SCHOOL = {"tech": "TEC", "macro": "MAC", "value": "VAL", "mom": "MOM", "quant": "QNT", "div": "DIV"}
LETTERS = "ABCD"
MODEL = os.environ.get("EXAM_MODEL", "openai/gpt-4o-mini")
ENDPOINT = "https://models.github.ai/inference/chat/completions"
TOP_K = 5
BATCH = 5
# 每人 20 題的配置（題型 → 題數）
MIX = [("concept_name", 3), ("concept_use", 3), ("calc", 4), ("term_name", 3), ("term_def", 3), ("basics", 2), ("law", 2)]


def iso_week(now=None):
    t = (now or datetime.now(timezone.utc)) + timedelta(hours=8)
    y, w, _ = t.isocalendar()
    return f"{y}-W{w:02d}"


def rng_for(*parts):
    return random.Random(int(hashlib.sha256("|".join(parts).encode()).hexdigest()[:16], 16))


def term_of(unit):
    """「名詞（指標）：本益比 (P/E)」→ 本益比 (P/E)；「概念卡（王建明）：本益比」→ 本益比"""
    return unit["title"].split("：", 1)[-1].strip()


def term_variants(term):
    out = {term}
    for part in re.split(r"[／/]", re.sub(r"\s*\([^)]*\)", "", term)):
        if part.strip():
            out.add(part.strip())
    out.add(re.sub(r"\s*\([^)]*\)", "", term).strip())
    return sorted(out, key=len, reverse=True)


def mask(text, term):
    for v in term_variants(term):
        text = text.replace(v, "＿＿")
    return text


def first(text, n=46):
    """選項用的段落摘句：取到第一個句號，太長就截斷"""
    s = text.split(" 怎麼用：")[0]
    s = s.split("。")[0] + ("。" if "。" in s else "")
    return s if len(s) <= n else s[: n - 1] + "…"


def how_to_use(unit):
    m = re.search(r"怎麼用：(.+)$", unit["text"])
    return m.group(1).strip() if m else None


def clean(text):
    return re.sub(r"\s+", "", text)


# ---------- 出題 ----------
def make_choice(r, qid, kind, stem, right, wrong_pool, source, note=""):
    wrong = [w for w in dict.fromkeys(wrong_pool) if w != right]
    if len(wrong) < 3:
        return None
    opts = [right] + r.sample(wrong, 3)
    r.shuffle(opts)
    return {"id": qid, "type": kind, "text": stem, "options": opts, "answer": LETTERS[opts.index(right)],
            "answer_text": right, "source": source, "note": note}


def self_check(q, catalog):
    """自我檢查：回傳不合格原因（空字串＝合格）"""
    if q is None:
        return "選項不足"
    if len(set(q["options"])) != 4:
        return "選項重複"
    if not all(c in catalog for c in q["source"]):
        return "來源段落不在文件庫"
    src = clean("".join(catalog[c]["title"] + catalog[c]["text"] for c in q["source"]))
    if q["type"] == "calc":
        if clean(q["note"]) not in src:
            return f"公式依據「{q['note']}」不在來源段落"
    else:
        ans = clean(q["answer_text"].rstrip("…"))
        if ans not in src:
            return "正確選項不是出自來源段落"
        if q["type"] in ("term_name", "concept_name") and ans in clean(q["text"]):
            return "題幹洩漏答案"
    return ""


def calc_question(r, qid, kind):
    """計算題：題目數字隨機，正確答案依段落公式算出，錯誤選項是常見算錯的方式"""
    if kind == "fee":
        amt = r.randrange(100, 2000) * 1000
        fee = round(amt * 0.001425)
        return ("BAS-CST-01", "0.1425%", f"買進成交金額 {amt:,} 元的股票，不打折時券商手續費大約是多少元？（四捨五入到整數）",
                f"{fee:,} 元", [f"{round(amt * 0.003):,} 元", f"{round(amt * 0.01425):,} 元", f"{fee * 2:,} 元", f"{round(amt * 0.001):,} 元"])
    if kind == "tax_stock":
        amt = r.randrange(100, 2000) * 1000
        return ("BAS-CST-02", "賣出金額×0.3%", f"賣出成交金額 {amt:,} 元的股票（不是當沖），證券交易稅是多少元？",
                f"{round(amt * 0.003):,} 元", [f"{round(amt * 0.001):,} 元", f"{round(amt * 0.001425):,} 元", f"{round(amt * 0.0015):,} 元", f"{round(amt * 0.03):,} 元"])
    if kind == "tax_etf":
        amt = r.randrange(100, 2000) * 1000
        return ("BAS-CST-03", "賣出金額×0.1%", f"賣出成交金額 {amt:,} 元的股票型 ETF，證券交易稅是多少元？",
                f"{round(amt * 0.001):,} 元", [f"{round(amt * 0.003):,} 元", f"{round(amt * 0.001425):,} 元", "0 元", f"{round(amt * 0.01):,} 元"])
    if kind == "yield":
        p = r.randrange(20, 400)
        d = round(p * r.uniform(0.02, 0.08), 1)
        y = d / p * 100
        return ("CON-DIV-01", "每股現金股利÷股價", f"股價 {p} 元、每股現金股利 {d} 元，現金殖利率是多少？（取到小數第一位）",
                f"{y:.1f}%", [f"{p / d:.1f}%", f"{y * 10:.1f}%", f"{d / (p + d) * 100 + 0.3:.1f}%", f"{y / 2:.1f}%"])
    if kind == "pe":
        eps = round(r.uniform(1, 20), 2)
        pe = r.randrange(6, 40)
        p = round(eps * pe, 1)
        return ("CON-VAL-01", "股價÷每股盈餘", f"股價 {p} 元、近四季每股盈餘（EPS）{eps} 元，本益比大約是幾倍？",
                f"{p / eps:.1f} 倍", [f"{eps / p * 100:.1f} 倍", f"{p / eps * 2:.1f} 倍", f"{p / eps / 2:.1f} 倍", f"{p * eps / 100:.1f} 倍"])
    if kind == "nhi":
        amt = r.randrange(25, 300) * 1000
        return ("BAS-CST-06", "單筆股利×2.11%", f"單筆現金股利 {amt:,} 元，會被扣多少二代健保補充保費？",
                f"{round(amt * 0.0211):,} 元", ["0 元", f"{round(amt * 0.01):,} 元", f"{round(amt * 0.085):,} 元", f"{round(amt * 0.211):,} 元"])
    raise ValueError(kind)


# 本站自己的介面用語不是投資專業知識，不出題
SITE_ONLY = {"很看好", "有點看好", "不好不壞", "不看好", "分數", "規則條件", "規則參考價", "加權共識", "採信權重", "分歧度", "互評",
             "健康檢查", "需要你介入", "on the loop", "6月報酬", "距高點", "一年均值", "同業比"}
CALC_KINDS = ["fee", "tax_stock", "tax_etf", "yield", "pe", "nhi"]


def generate(week, key, catalog):
    r = rng_for(week, key, "knowledge")
    units = list(catalog.values())
    pre = lambda p: [u for u in units if u["code"].startswith(p)]  # noqa: E731
    own = sorted(pre(f"CON-{SCHOOL[key]}-"), key=lambda u: u["code"])
    cons = pre("CON-")
    terms = [u for u in pre("BAS-TRM-") if term_of(u) not in SITE_ONLY]
    basics = pre("BAS-MYT-") + pre("BAS-PRN-") + pre("BAS-STP-")
    laws = pre("INS-LAW-")
    out, used, dropped = [], set(), []
    calc_order = r.sample(CALC_KINDS, len(CALC_KINDS))

    def one(kind, k):
        qid = f"KN-{SCHOOL[key]}-{len(out) + 1:02d}"
        if kind == "concept_name":
            u = own[k % len(own)]
            return make_choice(r, qid, kind, f"下面這段說的是哪個概念？\n{mask(u['text'].split(' 怎麼用：')[0], term_of(u))}",
                               term_of(u), [term_of(x) for x in cons], [u["code"]])
        if kind == "concept_use":
            u = own[k % len(own)]
            use = how_to_use(u)
            return use and make_choice(r, qid, kind, f"依概念卡「{term_of(u)}」，實務上怎麼用？", use,
                                       [how_to_use(x) for x in cons if how_to_use(x)], [u["code"]])
        if kind == "calc":
            src, note, stem, right, wrong = calc_question(r, qid, calc_order[k % len(calc_order)])
            return make_choice(r, qid, kind, stem, right, wrong, [src], note)
        if kind == "term_name":
            u = r.choice([x for x in terms if x["code"] not in used])
            return make_choice(r, qid, kind, f"下面這段解釋的是哪個名詞？\n{mask(u['text'], term_of(u))}",
                               term_of(u), [term_of(x) for x in terms], [u["code"]])
        if kind in ("term_def", "basics", "law"):
            pool = terms if kind == "term_def" else basics if kind == "basics" else laws
            u = r.choice([x for x in pool if x["code"] not in used])
            stem = f"「{term_of(u)}」是指？" if kind == "term_def" else f"關於「{u['title']}」，文件庫的說法是？"
            return make_choice(r, qid, kind, stem, first(u["text"]), [first(x["text"]) for x in pool], [u["code"]])
        raise ValueError(kind)

    for kind, n in MIX:
        made = 0
        for k in range(n * 6):
            if made == n:
                break
            q = one(kind, k if kind != "calc" else made)
            why = self_check(q, catalog)
            if why:
                dropped.append({"type": kind, "why": why})
                continue
            if any(q["text"] == x["text"] for x in out):
                continue
            used.update(q["source"])
            out.append(q)
            made += 1
        if made < n:
            raise RuntimeError(f"{key} 的「{kind}」只出得了 {made} 題")
    return out, dropped


# ---------- 檢索（只在有權讀的段落裡找）----------
def bigrams(s):
    s = clean(s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def retrieve(q, allowed, k=TOP_K):
    qb = bigrams(q["text"] + "".join(q["options"]))
    scored = sorted(allowed.values(), key=lambda u: (-len(qb & bigrams(u["title"] + u["text"])), u["code"]))
    return [u["code"] for u in scored[:k]]


# ---------- 作答者 ----------
PROFILE = json.loads((ROOT / "knowledge" / "advisors.zh.json").read_text(encoding="utf-8"))
NAMES = {"tech": "陳怡君（技術）", "macro": "林思遠（總經）", "value": "王建明（價值）", "mom": "周以恆（動能）", "quant": "張雅雯（量化）", "div": "劉淑芬（存股）"}


def prompt(key, batch, allowed):
    p = PROFILE[key]
    sys_msg = (f"你是理專{NAMES[key]}。經歷：{'；'.join(p['career'])}。評判標準：{'；'.join(p['criteria'])}。\n"
               "這是專業知識筆試。每題只能根據附上的文件庫段落作答，不可用段落以外的知識。"
               "每題回答一個選項字母，並在 cite 填你依據的那一段的段落代號（例如 BAS-TRM-07）。"
               "如果附上的段落沒有足夠資訊，answer 填 null。"
               '只輸出 JSON：{"answers":[{"id":"題號","answer":"A","cite":"段落代號"}]}')
    parts = []
    for q, ret in batch:
        docs = "\n".join(f"[{c}] {allowed[c]['title']}：{allowed[c]['text']}" for c in ret)
        opts = "\n".join(f"{LETTERS[i]}. {o}" for i, o in enumerate(q["options"]))
        parts.append(f"### 題號 {q['id']}\n{q['text']}\n{opts}\n可用段落：\n{docs}")
    return [{"role": "system", "content": sys_msg}, {"role": "user", "content": "\n\n".join(parts)}]


class Absent(Exception):
    pass


def github_models(messages, token):
    body = json.dumps({"model": MODEL, "messages": messages, "temperature": 0, "response_format": {"type": "json_object"}}).encode()
    for attempt in range(5):
        req = urllib.request.Request(ENDPOINT, data=body, method="POST", headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode())
            return json.loads(data["choices"][0]["message"]["content"])["answers"]
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt < 4:
                time.sleep(min(60, int(e.headers.get("retry-after") or 0) or 10 * (attempt + 1)))
                continue
            raise Absent(f"GitHub Models 回應 {e.code}") from None
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
            if attempt < 4:
                time.sleep(10 * (attempt + 1))
                continue
            raise Absent(f"GitHub Models 無法使用：{type(e).__name__}") from None
    raise Absent("GitHub Models 重試仍失敗")


def mock_answerer(mode):
    def ans(messages, batch):
        if mode == "blank":
            raise Absent("測試：缺考")
        out = []
        for q, ret in batch:
            wrong = LETTERS[(LETTERS.index(q["answer"]) + 1) % 4]
            cite = next((c for c in q["source"] if c in ret), q["source"][0])
            out.append({"id": q["id"], "answer": wrong if mode == "wrong" else q["answer"], "cite": "" if mode == "nocite" else cite})
        return out
    return ans


def sit(key, questions, catalog, answerer, pause=0.0):
    allowed = kb_gate.allowed_units(catalog, "staff", key)
    batch_all = [(q, retrieve(q, allowed)) for q in questions]
    got = {}
    for i in range(0, len(batch_all), BATCH):
        batch = batch_all[i:i + BATCH]
        for a in answerer(prompt(key, batch, allowed), batch) or []:
            if isinstance(a, dict) and a.get("id"):
                got[str(a["id"])] = a
        if pause and i + BATCH < len(batch_all):
            time.sleep(pause)
    items = []
    for q, ret in batch_all:
        a = got.get(q["id"], {})
        ans = str(a.get("answer") or "").strip().upper()[:1] or None
        cite = str(a.get("cite") or "")
        g = kb_gate.gate(cite, ret, "staff", catalog, key)
        raw = ans == q["answer"]
        items.append({**q, "retrieved": ret, "retrieved_has_source": any(c in ret for c in q["source"]), "got": ans, "cite": g["cited"],
                      "gate_ok": g["ok"], "gate_reasons": g["reasons"], "raw_ok": raw, "ok": raw and g["ok"]})
    right = sum(x["ok"] for x in items)
    return {"status": "已考", "score": round(right / len(items) * 100), "right": right, "raw_right": sum(x["raw_ok"] for x in items),
            "total": len(items), "items": items}


def run(week, catalog, answerer, pause=0.0):
    res = {"week": week, "model": MODEL, "role": "staff", "top_k": TOP_K,
           "catalog_sha": hashlib.sha256(json.dumps(sorted(catalog), ensure_ascii=False).encode()).hexdigest()[:16], "advisors": {}}
    down = ""
    for key in KEYS:
        qs, dropped = generate(week, key, catalog)
        try:
            if down:
                raise Absent(down)
            a = sit(key, qs, catalog, answerer, pause)
        except Absent as e:
            down = str(e)  # 一位缺考（連不上、額度用完）就不再試後面的人，避免整個排程卡在重試
            a = {"status": "缺考", "reason": str(e), "score": None, "right": None, "raw_right": None, "total": len(qs),
                 "items": [{**q, "got": None, "ok": None} for q in qs]}
        a["dropped"] = dropped
        res["advisors"][key] = a
    res["status"] = "缺考" if all(a["status"] == "缺考" for a in res["advisors"].values()) else "已考"
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--week", default=iso_week())
    ap.add_argument("--out", default="data/exam")
    ap.add_argument("--mock", choices=["oracle", "blank", "nocite", "wrong"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if not re.fullmatch(r"\d{4}-W\d{2}", a.week):
        sys.exit(f"週次格式不對：{a.week}")
    catalog = kb_gate.load_catalog(kb_gate.PUBLIC)
    if a.mock:
        answerer, pause = mock_answerer(a.mock), 0.0
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_MODELS_TOKEN")
        if token:
            answerer, pause = (lambda messages, batch: github_models(messages, token)), 5.0
        else:
            answerer, pause = mock_answerer("blank"), 0.0
    res = run(a.week, catalog, answerer, pause)
    if not a.mock and not os.environ.get("GITHUB_TOKEN") and not os.environ.get("GH_MODELS_TOKEN"):
        for x in res["advisors"].values():
            x["reason"] = "沒有 GitHub 權杖（只在 GitHub Actions 裡作答）"
    line = "　".join(f"{NAMES[k]} {v['score'] if v['score'] is not None else '缺考'}" for k, v in res["advisors"].items())
    print(f"知識筆試 {a.week}：{line}", file=sys.stderr)
    if a.dry:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return
    out = ROOT / a.out if not Path(a.out).is_absolute() else Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{a.week}-knowledge.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
