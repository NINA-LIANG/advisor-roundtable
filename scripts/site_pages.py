"""CR-020 子頁面：每檔股票／ETF 一頁（web/s/代號.html）、每天一頁的晨報與日誌存檔（web/day/日期.html），各附一個目錄頁。

參考德原觀音堂：每個問題、每間寺院、每天的故事都有自己的網址，搜尋引擎找得到、也能單獨分享。
這些頁面只放「事實」（收盤、財報、配息、ETF 持股），不放六位理專對個股的看法：看法留在首頁，
保守型使用者的 KYC 規則（憲章第四條）才不會被繞過。存檔頁的理專日誌與首頁同一套保守型遮蔽。

由 build_site.py 的 main() 呼叫；回傳 {相對路徑: (標題, 摘要, 導覽目前頁, 資料日期, 模板內容)}。
"""

import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
SITE = "https://nina-liang.github.io/advisor-roundtable/"
# 理專憲章第四條「守風險」：存檔頁和理專辦公室一樣，保守型看不到個股（非 ETF）的日誌與對話
KYC_JS = """<script>
// 理專憲章第四條「守風險」：和首頁、晨報、理專辦公室一樣，保守型使用者看不到個股（非 ETF）的看法與交易
const KYC_BLOCK="保守型";
const kyc=(()=>{try{return JSON.parse(localStorage.getItem("kyc"))}catch(e){return null}})();
if(kyc===KYC_BLOCK){
  document.querySelectorAll("[data-c]").forEach(el=>{
    if(el.dataset.c.split(" ").some(c=>c&&!c.startsWith("00"))){el.textContent="不提供（保守型）";el.classList.add("hidden-line")}
  });
  const n=document.getElementById("kycnote");if(n)n.hidden=false;
}
// 守風險：存檔頁結束
</script>"""
LINES = [("seen", "看了什麼"), ("view", "今天的看法"), ("worry", "我的盲點"), ("trade", "今天的交易"), ("plan", "明天要盯"), ("sign", "")]
CHECKS = {"fields": "只用允許的資料", "range": "分數在範圍內", "words": "沒有禁語", "data": "和證交所一致", "repeat": "重算一致", "logged": "有紀錄"}


def js(path, default=None):
    p = ROOT / path
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def e(s):
    return escape(str(s if s is not None else ""))


def plain_name(n):
    """CR-065：證交所在部分股票名稱後面加 *（例如 國巨*），ETF 持股明細沒有，對照時去掉"""
    return n.rstrip("*")


def num(x, d=2):
    return "—" if x is None else f"{x:,.{d}f}"


def shell(body, script=""):
    read = lambda p: p.read_text(encoding="utf-8")
    t = read(WEB / "sub.template.html").replace("/*BASECSS*/", read(WEB / "_base.css"))
    return t.replace("<!--BODY-->", body).replace("<!--SCRIPT-->", script)


def bars(rows, unit="%"):
    if not rows:
        return ""
    top = max(v for _, v in rows) or 1
    return "".join(f'<div class="bar"><span>{e(n)}</span><i style="width:{max(2, v / top * 55):.0f}%"></i><em>{v:g}{unit}</em></div>'
                   for n, v in rows)


# ---------------------------------------------------------------- 每檔股票／ETF
def stock_pages():
    uni = js("data/universe.json")
    fin = js("data/financials.json", {"fin": {}, "cols": [], "mrev": []})
    div = js("data/dividends.json", {"up": [], "past": [], "yld": [], "etf": []})
    hold = js("data/etf_holdings.json", {"etfs": {}})["etfs"]
    yld = {r[0]: r for r in div["yld"]}
    etfdiv = {r[0]: r for r in div["etf"]}
    mrev = dict(fin.get("mrev", []))
    qby = dict(fin.get("q_by") or [])
    cols = fin.get("cols", [])
    name2code = {plain_name(r[1]): r[0] for r in uni["stock"]}
    own = {}
    for ec, h in hold.items():
        for n, w in h.get("h", []):
            if plain_name(n) in name2code:
                own.setdefault(name2code[plain_name(n)], []).append((ec, w))
    ename = {r[0]: r[1] for r in uni["etf"]}
    events = {}
    for r in div["up"]:
        events.setdefault(r[1], []).append(("預告", r[0], r[4], r[5], None))
    for r in div["past"]:
        events.setdefault(r[1], []).append(("已除", r[0], r[4], r[7], r[6]))
    out, asof = {}, uni["asof"]

    def ev_table(code):
        ev = sorted(events.get(code, []), key=lambda x: x[1], reverse=True)
        if not ev:
            return '<p class="muted">近期沒有除權息紀錄。</p>'
        rows = "".join(f"<tr><td>{e(d)}</td><td>{e(k)}</td><td>{e(t)}</td><td>{num(v, 3) if isinstance(v, (int, float)) else '—'}</td>"
                       f"<td>{num(ref) if isinstance(ref, (int, float)) else '—'}</td></tr>" for k, d, t, v, ref in ev)
        return ('<div class="scroll"><table class="tbl"><thead><tr><th>日期</th><th>狀態</th><th>權／息</th><th>現金股利或權值＋息值</th>'
                f"<th>參考價</th></tr></thead><tbody>{rows}</tbody></table></div>")

    def jump(code):
        return (f'<div class="jump"><a class="btn" href="market.html#{code}">📇 在台股全覽看</a>'
                f'<a class="btn" href="dividend.html#{code}">💰 除權息行事曆</a><a class="btn" href="sim.html#{code}">🐷 模擬倉練習</a>'
                f'<a class="btn" href="index.html#{code}">✨ 六位理專怎麼看</a></div>')

    for code, name, mk, ind, close, chg, tv, yr, cap in uni["stock"]:
        f = dict(zip(cols, fin["fin"].get(code, []))) if code in fin["fin"] else {}
        y = yld.get(code)
        prev = (close or 0) - (chg or 0)
        pc = f"{chg / prev * 100:+.2f}%" if close and chg is not None and prev else "—"  # CR-027：漲跌是空的就不算
        m = mrev.get(code)
        held = sorted(own.get(code, []), key=lambda x: -x[1])
        title = f"{code} {name}｜股價、殖利率、財報與 ETF 持有｜理專圓桌"
        desc = (f"{name}（{code}，{mk}・{ind}）{asof} 收盤 {num(close)} 元，"
                + (f"殖利率 {y[3]}%、本益比 {y[4] or '—'}、" if y else "")
                + f"有 {len(held)} 檔 ETF 持有。最新財報、月營收與除權息紀錄，每個交易日依公開資料更新。")
        fin_html = ""
        if f:
            q = qby.get(code, fin.get("quarter", ""))
            fin_html = (f'<h2>財報（{e(q)} 累計，億元）</h2><div class="kv">'
                        f'<div><small>營收</small><b>{num(f.get("rev"))}</b></div><div><small>營業利益</small><b>{num(f.get("op"))}</b></div>'
                        f'<div><small>稅後淨利</small><b>{num(f.get("np"))}</b></div><div><small>每股盈餘（元）</small><b>{num(f.get("eps"))}</b></div>'
                        f'<div><small>每股淨值（元）</small><b>{num(f.get("bvps"))}</b></div><div><small>負債／資產</small>'
                        f'<b>{num(f["liab"] / f["assets"] * 100, 1) + "%" if f.get("assets") else "—"}</b></div></div>')
        if m:
            fin_html += (f'<p>{e(m[0])} 月營收 {num(m[1])} 億元，月增 {num(m[2], 1)}%、年增 {num(m[3], 1)}%；'
                         f'今年累計 {num(m[4])} 億元，年增 {num(m[5], 1)}%。</p>')
        body = (f'  <header><span class="code">{e(code)}・{e(mk)}</span><h1>{e(name)}<span class="tag">{e(ind)}</span></h1>'
                f'<p class="muted">資料日期 {e(asof)}。這一頁只整理公開資料，<b>不是</b>買賣建議；六位理專的看法請到首頁查。</p></header>\n'
                f'  <section class="box"><div class="kv"><div><small>收盤</small><b>{num(close)}</b></div><div><small>漲跌</small><b>{num(chg)}（{pc}）</b></div>'
                f'<div><small>成交值</small><b>{num(tv)} 億</b></div><div><small>殖利率</small><b>{(str(y[3]) + "%") if y and y[3] is not None else "—"}</b></div>'
                f'<div><small>本益比</small><b>{(y[4] or "—") if y else "—"}</b></div><div><small>淨值比</small><b>{(y[5] or "—") if y else "—"}</b></div>'
                f'<div><small>股本</small><b>{num(cap, 1)} 億</b></div><div><small>上市（櫃）年</small><b>{e(yr or "—")}</b></div></div>{jump(code)}</section>\n'
                + (f'  <section class="box">{fin_html}</section>\n' if fin_html else "")
                + f'  <section class="box"><h2>除權息</h2>{ev_table(code)}</section>\n'
                f'  <section class="box"><h2>哪些 ETF 持有它（{len(held)} 檔）</h2>'
                + (bars([(f"{c} {ename.get(c, '')}", w) for c, w in held]) if held else '<p class="muted">已收錄持股的 ETF 都沒有持有它。</p>')
                + '<p class="muted" style="font-size:13px">比重是這檔股票占該 ETF 的百分比，只算已收錄持股明細的 ETF，資料每週更新。</p></section>\n'
                f'  <p><a href="s/">← 全部股票與 ETF</a></p>')
        out[f"s/{code}.html"] = (title, desc, "market.html", asof, shell(body))

    for code, name, mk, kind, close, chg, tv in uni["etf"]:
        h = hold.get(code, {})
        d = etfdiv.get(code)
        prev = (close or 0) - (chg or 0)
        pc = f"{chg / prev * 100:+.2f}%" if close and chg is not None and prev else "—"  # CR-027：漲跌是空的就不算
        title = f"{code} {name}｜ETF 持股、配息與產業分布｜理專圓桌"
        desc = (f"{name}（{code}，{kind} ETF）{asof} 收盤 {num(close)} 元"
                + (f"，近一年配息 {d[3]} 元" if d and d[3] else "") + "。前幾大持股、產業分布與除權息紀錄，依公開資料更新。")
        hold_html = ""
        if h.get("sec"):
            hold_html += f'<h2>產業／資產分布 <small class="muted">{e(h.get("sd", ""))}</small></h2>{bars(h["sec"])}'
        if h.get("h"):
            hold_html += (f'<h2>持股明細 <small class="muted">{e(h.get("hd", ""))}・共 {h.get("n", len(h["h"]))} 檔</small></h2>'
                          + bars([(f"{name2code.get(plain_name(n), '')} {n}".strip(), w) for n, w in h["h"]]))
        body = (f'  <header><span class="code">{e(code)}・{e(mk)}</span><h1>{e(name)}<span class="tag">{e(kind)}</span></h1>'
                f'<p class="muted">資料日期 {e(asof)}。這一頁只整理公開資料，<b>不是</b>買賣建議。</p></header>\n'
                f'  <section class="box"><div class="kv"><div><small>收盤</small><b>{num(close)}</b></div><div><small>漲跌</small><b>{num(chg)}（{pc}）</b></div>'
                f'<div><small>成交值</small><b>{num(tv)} 億</b></div><div><small>近一年配息</small><b>{(str(d[3]) + " 元") if d and d[3] else "—"}</b></div></div>'
                + (f'<p>{e(h["d"])}</p>' if h.get("d") else "") + f'{jump(code)}</section>\n'
                + (f'  <section class="box">{hold_html}</section>\n' if hold_html else "")
                + f'  <section class="box"><h2>除權息</h2>{ev_table(code)}</section>\n'
                f'  <p><a href="s/">← 全部股票與 ETF</a></p>')
        out[f"s/{code}.html"] = (title, desc, "market.html", asof, shell(body))

    groups = {}
    for r in uni["stock"]:
        groups.setdefault(r[3] or "其他", []).append(r)
    for r in uni["etf"]:
        groups.setdefault(f"ETF・{r[3]}", []).append(r)
    idx = "".join(f'  <section class="box"><h2>{e(g)}（{len(rs)}）</h2><div class="idx">'
                  + "".join(f'<a href="s/{e(r[0])}.html">{e(r[0])} {e(r[1])}</a>' for r in rs) + "</div></section>\n"
                  for g, rs in sorted(groups.items(), key=lambda x: (x[0].startswith("ETF"), x[0])))
    body = (f'  <header><h1>全部股票與 ETF 📇</h1><p class="muted">上市櫃 {len(uni["stock"]):,} 檔股票、{len(uni["etf"]):,} 檔 ETF，'
            f'每一檔都有自己的網址，可以直接分享。資料日期 {e(asof)}。要篩選與排序請用<a href="market.html">台股全覽</a>。</p></header>\n{idx}')
    out["s/index.html"] = ("全部股票與 ETF 一覽｜理專圓桌", f"上市櫃 {len(uni['stock']):,} 檔股票與 {len(uni['etf']):,} 檔 ETF，每一檔一頁：收盤、殖利率、財報、除權息與 ETF 持股。",
                           "market.html", asof, shell(body))
    return out


# ---------------------------------------------------------------- 每日存檔
def day_pages(adv):
    days = sorted((ROOT / "data" / "archive").glob("????-??-??.json"), reverse=True)
    A = {a["key"]: a for a in adv}
    out = {}
    lst = []
    for i, p in enumerate(days):
        d = json.loads(p.read_text(encoding="utf-8"))
        day, desk, rep = d["asof"], d.get("desk") or {}, d.get("report") or {}
        parts = []
        if rep.get("advisors"):
            heads = "".join(f"<th>{e(v)}</th>" for v in CHECKS.values())
            rows = "".join(f"<tr><td style=\"white-space:nowrap\">{e(A.get(k, {}).get('emoji', ''))} {e(a.get('name'))}</td>"
                           + "".join(f"<td title=\"{e(a['checks'].get(c, ''))}\">{e(str(a['checks'].get(c, '—'))[:1])}</td>" for c in CHECKS)
                           + "</tr>" for k, a in rep["advisors"].items())
            bad = sum(str(v).startswith("✗") for a in rep["advisors"].values() for v in a["checks"].values())
            parts.append(f'  <section class="box"><h2>晨報檢查</h2><p class="muted">{"全部通過。" if not bad else f"有 {bad} 個 ✗，滑過或點格子看原因。"}'
                         f'每一項的意思見<a href="report.html">理專晨報</a>。</p><div class="scroll"><table class="tbl"><thead><tr><th>理專</th>{heads}</tr></thead>'
                         f"<tbody>{rows}</tbody></table></div></section>\n")
        if desk.get("journals"):
            js_html = ""
            for k, j in desk["journals"].items():
                a = A.get(k, {})
                dl = "".join((f"<dt>{e(lab)}</dt>" if lab else "") + "".join(
                    f'<dd data-c="{e(" ".join(map(str, l.get("c", []))))}">{e(l["t"])}</dd>' for l in j["lines"].get(key, []))
                    for key, lab in LINES if j["lines"].get(key))
                js_html += (f'<div class="jr" style="--tape:{e(a.get("tape", "#f1e2d6"))}"><h3>{e(a.get("emoji", ""))} {e(j.get("name"))}'
                            f' <small class="muted">{e(a.get("style", ""))}</small></h3><dl>{dl}</dl></div>')
            parts.append(f'  <section class="box"><h2>六位理專的工作日誌</h2><p id="kycnote" class="muted" hidden>你的風險屬性是保守型，個股的看法與交易不顯示（理專憲章第四條）。</p>{js_html}</section>\n')
        if desk.get("talks"):
            t_html = "".join(
                '<div class="talk">' + "".join(
                    f'<p data-c="{"" if t.get("etf") else e(t.get("c", ""))}"><b>{e(A.get(m["who"], {}).get("name", m["who"]))}</b>：{e(m["t"])}</p>'
                    for m in t.get("msgs", [])) + "</div>" for t in desk["talks"])
            parts.append(f'  <section class="box"><h2>圓桌對話</h2><p class="muted">被提醒的理專只記下來，分數照自己的規則算（理專憲章第二條）。</p>{t_html}</section>\n')
        newer = days[i - 1].stem if i > 0 else None
        older = days[i + 1].stem if i + 1 < len(days) else None
        nav = (f'  <p class="pager">{f"<a href=\"day/{older}.html\">← {older}</a>" if older else "<span></span>"}'
               f'<a href="day/">全部日期</a>{f"<a href=\"day/{newer}.html\">{newer} →</a>" if newer else "<span></span>"}</p>\n')
        mood = desk.get("mood") or {}
        body = (f'  <header><h1>{e(day)} 理專晨報與日誌 🗓️</h1><p class="muted">這是 {e(day)} 收盤後六位虛構 AI 理專的檢查結果、工作日誌與對話存檔，'
                f'寫好之後不再修改。內容全部依固定規則產生，不是投資建議。'
                + (f"當天看了 {desk.get('n', 0)} 檔，{mood.get('bull', 0)} 個看好、{mood.get('bear', 0)} 個不看好。" if desk else "")
                + f'</p></header>\n{nav}{"".join(parts)}{nav}')
        out[f"day/{day}.html"] = (f"{day} 理專晨報與工作日誌｜理專圓桌",
                                  f"{day} 收盤後，六位 AI 理專的晨報檢查、第一人稱工作日誌與圓桌對話存檔。依固定規則產生，非投資建議。",
                                  "desk.html", day, shell(body, KYC_JS))
        lst.append((day, desk, rep))
    items = "".join(f'<a href="day/{d}.html">{d}' + (f"（{x.get('n', 0)} 檔）" if x else "") + "</a>" for d, x, _ in lst)
    body = (f'  <header><h1>每日存檔 🗓️</h1><p class="muted">理專晨報與辦公室日誌每天一頁，共 {len(lst)} 天，寫好之後不再修改。'
            f'最新的一天也可以在<a href="desk.html">理專辦公室</a>看；想每天收到通知可以<a href="feed.xml">訂閱 RSS</a>。</p></header>\n'
            f'  <section class="box"><div class="idx">{items}</div></section>\n')
    out["day/index.html"] = ("每日存檔｜理專圓桌", "理專晨報與六位 AI 理專工作日誌的每日存檔，每天一頁永久網址。",
                             "desk.html", lst[0][0] if lst else "", shell(body))
    return out


def build_all(adv):
    return {**stock_pages(), **day_pages(adv)}
