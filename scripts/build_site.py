"""把知識庫與台股資料嵌入網頁模板，產生單一檔案的 web/*.html（每頁都套上共用導覽列與頁尾）。

指令契約見 knowledge/governance/contracts.json 的 build_site：只搬資料，不改寫、不補值；
建置前跑 contracts.check_all、建置後跑 contracts.check_public，有錯就停，不發佈。

用法：python scripts/fetch_twse.py && python scripts/fetch_rates.py && python scripts/build_site.py
      python scripts/build_site.py --bare OUTDIR   產生不含 <html>/<head> 外殼的版本（給 Claude Artifact 發佈）
"""

import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timedelta, timezone
from html import escape as html_escape
from urllib.parse import quote
import sys
from pathlib import Path

import calendar_lessons
import contracts
from validate_data import DATASETS, validate

CAL_EVENTS = calendar_lessons.events

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
# 各頁在 Claude Artifact 上的網址；部署到 GitHub Pages 時改成相對連結
ARTIFACT_URLS = {
    "https://claude.ai/artifact/Vj54WYe91o3L2eYVQMpLDT": "index.html",
    "https://claude.ai/artifact/M9a9miXiw6A48VKovkJVqb": "sim.html",
    "https://claude.ai/artifact/Bmc4PG8mYgvAV9iEik8PDz": "rates.html",
    "https://claude.ai/artifact/DMkJkY1CJP7BVhm61qV4Fx": "news.html",
    "https://claude.ai/artifact/RK74vfRrALWhutPXahWRtu": "learn.html",
    "https://claude.ai/artifact/Aj4eFHk9RZrjkuUmr7kRXb": "market.html",
    "https://claude.ai/artifact/UNwf3YLPP6nXTWfRGVrPaw": "dividend.html",
}
ABOUT_URL = "https://claude.ai/artifact/4yrjpspWAKxAFJ6zeodjpA"
ARTIFACT_URLS[ABOUT_URL] = "about.html"
LAB_URL = "https://claude.ai/artifact/2mfKRYx1SjgSHwN6w67Eu9"
ARTIFACT_URLS[LAB_URL] = "lab.html"
SITE_URL = "https://nina-liang.github.io/advisor-roundtable/"
# 資料狀態頁只在 GitHub Pages 上（要讀每日更新的結果），Artifact 版連到那裡
ARTIFACT_URLS[SITE_URL + "status.html"] = "status.html"
# 論文實驗頁也只在 GitHub Pages 上（要送資料到 DataPipe）
ARTIFACT_URLS[SITE_URL + "study.html"] = "study.html"
# 理專憲章只在 GitHub Pages 上（核心規範只保留一份正本）
ARTIFACT_URLS[SITE_URL + "charter.html"] = "charter.html"
ARTIFACT_URLS[SITE_URL + "corrections.html"] = "corrections.html"
ARTIFACT_URLS[SITE_URL + "report.html"] = "report.html"
# 文件庫（CR-016）只在 GitHub Pages 上
ARTIFACT_URLS[SITE_URL + "kb.html"] = "kb.html"
# 理專辦公室（CR-010）讀每日更新產生的日誌與帳戶，只在 GitHub Pages 上
ARTIFACT_URLS[SITE_URL + "desk.html"] = "desk.html"
# 理專週考（CR-018）讀每週考試產生的成績，只在 GitHub Pages 上
ARTIFACT_URLS[SITE_URL + "exam.html"] = "exam.html"
# CR-019：值勤紀錄、求助專線、意見箱只在 GitHub Pages 上
for _p in ("duty.html", "help.html", "feedback.html", "calendar.html", "class.html", "mood.html", "weekly.html", "academy.html",
           "discipline.html", "insider.html"):
    ARTIFACT_URLS[SITE_URL + _p] = _p
PAGE_URL = {rel: url for url, rel in ARTIFACT_URLS.items()}
# 全站導覽（CR-028）：桌機是四個下拉選單，內容與左側目錄同一份（DRAWER），手機收進左側目錄
MENU_LABEL = {"學": "學習", "查": "查資料", "做": "練習", "站": "關於"}
# 實驗頁不放導覽列與目錄：論文第七版不含使用者實驗，倫理審查也還沒辦，只能透過研究者發的連結進入（目前暫停收資料）
# 左側目錄：分組標題、副標，每項的圖示（數字由 pages() 依資料算）
DRAWER = [("學", "打好基本功", [("class.html", "📖", "投資教室"), ("news.html", "📰", "人氣小報")]),
          ("查", "看懂市場資料", [("market.html", "📇", "台股全覽"), ("calendar.html", "📅", "行事曆"), ("rates.html", "🏦", "存款利率")]),
          ("做", "練習自己判斷", [("index.html", "✨", "理專圓桌"), ("desk.html", "🗂️", "理專辦公室"), ("sim.html", "🐷", "自己練習"),
                             ("exam.html", "📝", "理專考場")]),
          ("站", "認識這個網站", [("about.html", "📖", "關於本站"), ("academy.html", "🎓", "研究與文件"),
                                 ("report.html", "🩺", "每日檢查紀錄"), ("help.html", "☎️", "求助與意見")])]
# CR-035 合併重複頁面：同一組在導覽只留一個入口（第一頁），頁首一排分頁切換；每頁網址不變，舊連結、分享與搜尋收錄都不受影響
# CR-037 再併四組（關於、研究與文件、求助與意見、自己練習），今天的心情與理專內行筆記併進投資教室：導覽 19→13 項
# 每組：(組名, [(頁面, 圖示, 分頁名稱, 一句話說明)])
TABS = [("投資教室", [("class.html", "📖", "每天一課", "每天一個小觀念，三分鐘讀完"),
                    ("learn.html", "🌱", "一頁看完重點", "心法、新手步驟、費用、迷思與名詞小抄，一次看完"),
                    ("insider.html", "🔍", "理專內行筆記", "理專這行的規矩、警訊、本站用語與延伸閱讀"),
                    ("mood.html", "🎐", "今天的心情", "選一種心情，讀一段老書、聽六位理專各說一句")]),
        ("理專辦公室", [("desk.html", "🗂️", "今天的辦公室", "日誌、圓桌會議、共識表與虛擬帳戶"),
                     ("weekly.html", "🗒️", "每週回顧", "每週替六位理專各寫一段")]),
        ("自己練習", [("sim.html", "🐷", "百萬模擬倉", "用 100 萬虛擬資金跟著理專買賣"),
                    ("discipline.html", "🧭", "我的投資紀律", "記下自己的持股與紀律，資料只留在你的瀏覽器")]),
        ("理專考場", [("exam.html", "📝", "理專週考", "考六位理專：每週六自動考三科"),
                    ("lab.html", "🧪", "抓錯練習", "考你：資料被故意弄壞，看你抓不抓得到")]),
        ("行事曆", [("calendar.html", "📅", "投資行事曆", "月營收、財報、央行與聯準會、ETF 除權息"),
                  ("dividend.html", "💰", "除權息", "全部個股與 ETF 的除權息預告、填息與殖利率排行")]),
        ("關於本站", [("about.html", "📖", "關於本站", "六位理專的規則、資料來源、隱私與限制"),
                    ("charter.html", "📜", "理專憲章", "理專必須遵守的原則與衝突時的優先順序"),
                    ("corrections.html", "🔍", "勘誤紀錄", "錯在哪裡、為什麼錯、怎麼修正")]),
        ("研究與文件", [("academy.html", "🎓", "研究室", "這個網站一路怎麼改、怎麼補洞的治理個案"),
                     ("kb.html", "📚", "文件庫", "規章、變更紀錄、法規重點，有代號、出處與版本")]),
        ("每日檢查紀錄", [("report.html", "📋", "理專檢查", "理專晨報：資料、分數、禁語、數字有沒有對"),
                      ("duty.html", "🕯️", "排程紀錄", "每個自動排程幾點跑、成功或失敗"),
                      ("status.html", "🩺", "資料日期", "每份資料更新到哪一天、公開下載")]),
        ("求助與意見", [("help.html", "☎️", "求助專線", "遇到詐騙、借錢投資或心裡很苦時可以打的專線"),
                     ("feedback.html", "💌", "意見箱", "匿名告訴我們哪裡不清楚或有錯")])]
TAB_OF = {rel: (name, items) for name, items in TABS for rel, *_ in items}
DISCLAIMER = ("示範與教育用途，非投資建議。資料來自證交所、櫃買中心等公開資料（盤後快照，非即時）。"
              "理專皆為虛構角色，選股是固定規則的計算結果，不保證準確。本站不收費、不收廣告、不提供個人化推介；"
              "依證券投資信託及顧問法，提供有價證券推介建議並收取報酬須取得投顧執照。實際投資請自行判斷並諮詢合格專業人員。")
SITE_NAME = "理專圓桌"
# 每頁的分頁標題與搜尋／分享摘要（只用在 GitHub Pages 版）
META = {
    "index.html": ("理專圓桌｜六位 AI 理專的台股 ETF 推薦",
                   "六位方法不同的 AI 理專，每個交易日依證交所收盤資料從台股與 ETF 挑標的、互相質疑，理由與數字全部攤開。示範與教育用途，非投資建議。"),
    "sim.html": ("百萬模擬倉｜理專圓桌", "用 100 萬虛擬資金跟著六位 AI 理專買賣台股，看哪一套方法績效好、回檔多深。資料存在你的瀏覽器，不需註冊。"),
    "rates.html": ("存款利率比較｜理專圓桌", "台灣各銀行活存、定存牌告利率一次比較，依中央銀行資料每個交易日更新，附存款保險與試算。"),
    "news.html": ("投資人氣小報｜理專圓桌", "台股定期定額排行、ETF 受益人數與熱門話題的每月整理，看大家在買什麼、為什麼。"),
    "learn.html": ("投資入門教室｜理專圓桌", "十分鐘看懂殖利率、本益比、內扣費用、除權息與稅費，附白話名詞表，給剛開始投資台股與 ETF 的人。"),
    "market.html": ("台股全覽｜理專圓桌", "上市、上櫃全部股票與 ETF 一覽，可依市場與產業篩選、依成交值與漲跌排序，並查看 ETF 持股與產業分布。"),
    "dividend.html": ("除權息行事曆｜理專圓桌", "台股與 ETF 除權息預告、結果與殖利率，依證交所、櫃買中心資料每個交易日更新。"),
    "about.html": ("關於本站｜理專圓桌", "理專圓桌是一位不寫程式的需求者用生成式 AI 建置的示範網站，也是碩士論文的主個案：六位虛構 AI 理專的規則、資料來源、隱私說明與限制。"),
    "desk.html": ("理專辦公室｜理專圓桌", "六位虛構 AI 理專每天的工作日誌、圓桌互評對話、意見彙整報表，以及各自 100 萬虛擬帳戶的持股與交易。內容依固定規則產生，非投資建議。"),
    "report.html": ("理專晨報｜理專圓桌", "六位 AI 理專每天的動作紀錄與晨報：是否只用允許的資料、分數是否在範圍內、有沒有禁語、數字是否和證交所一致。"),
    "corrections.html": ("勘誤紀錄｜理專圓桌", "理專圓桌公開的錯誤與修正紀錄：錯在哪裡、為什麼會錯、怎麼修正，以及原始修正紀錄。"),
    "charter.html": ("理專憲章｜理專圓桌", "六位 AI 理專必須遵守的宗旨、六條根本原則與衝突時的優先順序，以及資料隱私與憲章的修改程序。"),
    "kb.html": ("文件庫｜理專圓桌", "理專圓桌的規章、變更紀錄、法規重點與業務知識，整理成有代號、出處、日期、版本與權限的文件庫；每一個規則找得到依據，每一次修改找得到決定者。"),
    "exam.html": ("理專週考・理專考場｜理專圓桌", "六位 AI 理專每週自動考三科：文件庫知識筆試、情境判斷、推薦事後驗證，外加底線檢查。標準答案來自文件庫、事先定稿的題型與真實股價，不是理專自己寫的。考的是專業，不是會不會賺錢。"),
    "lab.html": ("抓錯練習・理專考場｜理專圓桌", "考你，不是考理專：在台股資料裡故意埋入 48 種錯誤，看你、AI 理專與看門狗能不能抓出來。參考 AIOpsLab 的故障注入評測。"),
    "status.html": ("資料狀態｜理專圓桌", "理專圓桌每份資料的日期、筆數與更新狀態，以及公開資料下載與歷史快照。"),
    "404.html": ("找不到這一頁｜理專圓桌", "這個網址沒有內容，從這裡回到理專圓桌的各個頁面。"),
    "duty.html": ("理專今天做了什麼｜理專圓桌", "理專圓桌每一個自動排程的值勤紀錄：每日更新、上線巡檢、理專週考幾點開始、做了什麼、成功或失敗，最近 14 天全部公開。"),
    "calendar.html": ("投資行事曆｜理專圓桌", "月營收、財報期限、央行理監事會、美國聯準會利率決策與 ETF 除權息，一次整理，可訂閱到 Google 日曆或 iPhone 日曆。"),
    "class.html": ("理專教室・每天一課｜理專圓桌", "四個單元、77 課的投資入門課表，每天一個小觀念三分鐘讀完：投資原則、開始步驟、費用與迷思、投資名詞。"),
    "mood.html": ("今天的投資心情｜理專圓桌", "怕跌、想追高、套牢、踏空、想全押、賠錢很難受：選一種心情，看一本公有領域老書怎麼說，再聽六位 AI 理專各說一句。只談心態，不談個股。"),
    "weekly.html": ("理專週觀察｜理專圓桌", "每週替六位 AI 理專各寫一段：上班幾天、前三名換了幾次、和同事互相提醒幾次、週考幾分。不比報酬、不排名。"),
    "academy.html": ("研究室：依規則，不依理專｜理專圓桌", "一人加 AI 打造多代理理專網站的治理個案：快速迭代中出現的缺口、補上的機制，以及需求者在流程中的位置。"),
    "discipline.html": ("我的投資紀律｜理專圓桌", "寫下自己的緊急預備金、比重上限與賣出條件，買賣前用六題自我檢查，再拿持股比重對照自己的規則。全部在瀏覽器裡計算，不上傳、不推薦標的。"),
    "insider.html": ("理專內行筆記｜理專圓桌", "理專這行的法規底線、業內規矩、警訊、利益衝突與證照，每條附出處；加上本站用語解釋與公有領域的延伸閱讀書單。"),
    "help.html": ("求助專線｜理專圓桌", "遇到投資詐騙、借錢投資或心裡很苦時的固定提醒與專線：165 反詐騙、金融消費評議中心、法律扶助、安心專線 1925。"),
    "feedback.html": ("意見箱｜理專圓桌", "給理專圓桌的匿名意見：數字不對、說法看不懂、想要的新功能。不公開、不需要留名字。"),
    "study.html": ("理專圓桌研究｜投資判斷實驗", "論文使用者實驗：用歷史股市資料判斷要不要買，研究人如何使用 AI 理專的建議。"),
}
# 不放進 sitemap、不給搜尋引擎收錄的頁面；實驗頁只透過研究者發的連結進入
UNLISTED = ("404.html", "study.html")
# 實驗頁把作答資料送到 DataPipe（免費的線上實驗資料收集服務，資料轉存到研究者在 DataPipe 後台設定的儲存空間，正式施測前請確認實際位置）
DATAPIPE = "https://pipe.jspsych.org"
EXP = ROOT / "knowledge" / "experiment"
# 選用：GoatCounter 流量分析（不設 cookie）。在 repo 的 Actions 變數設定 GOATCOUNTER_CODE 才會啟用
GOATCOUNTER = os.environ.get("GOATCOUNTER_CODE", "").strip()
# CR-019 意見箱：Google 表單（或其他免費表單）的網址，在 repo 的 Actions 變數設定 FEEDBACK_FORM_URL 才會出現按鈕
FEEDBACK_URL = os.environ.get("FEEDBACK_FORM_URL", "").strip()
FEED = "feed.xml"
# CR-023 英文版：只翻關於、憲章、週考三頁，放 web/en/；正本仍是中文（憲章英文頁寫明以中文為準）
EN = {"about.html": ("About Advisor Roundtable | Six AI advisors on Taiwan stocks and ETFs",
                     "A research prototype on human-in-the-loop design: six fictional AI advisors judge Taiwan-listed stocks and ETFs with fixed, transparent rules and public data. Not investment advice."),
      "charter.html": ("The Roundtable Advisor Charter | Advisor Roundtable",
                       "The purpose, six fundamental principles, order of priority and amendment procedure that the six AI advisors of Advisor Roundtable must follow. English translation; the Chinese text is authoritative."),
      "exam.html": ("The advisors' weekly exam | Advisor Roundtable",
                    "Every Saturday the six AI advisors are tested automatically in three subjects: a knowledge test answered from the document library, judgment scenarios, and a look back at last week's picks. Answer keys come from the library, fixed templates and real prices; nobody is ranked.")}
EN_DISCLAIMER = ("For demonstration and education only; not investment advice. Data from public sources such as the Taiwan Stock Exchange and Taipei Exchange "
                 "(end-of-day snapshots, not live). The advisors are fictional; their picks are the output of fixed rules and are not guaranteed to be accurate. "
                 "The site charges nothing, carries no ads and gives no personalised recommendations. Please make your own decisions and consult a qualified professional.")
CTX = {}   # pages() 算好的名詞表與目錄數字，給 CR-020 子頁面共用
SHELL = '<!doctype html>\n<html lang="zh-Hant">\n<head>\n{head}\n</head>\n<body>\n{body}\n</body>\n</html>\n'



def experiment_paused():
    """論文實驗是否暫停收資料；設定不是明確的 false 就當作暫停"""
    return json.loads(read(EXP / "config.json"))["study"].get("paused") is not False


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def engine_sha():
    """和 scripts/advisor_engine.mjs 的 ENGINE_SHA 同一個算法：規則區＋互評條件"""
    src = read(WEB / "index.template.html")

    def cut(a, b):
        return src[src.index(a):src.index(b)]
    return sha16(cut("// ---------- 台股資料", "const TABS=") + cut("const REVIEWER=", "function health("))


def governance_json():
    """CR-057：首頁與文件庫的治理資訊（資料日、版本雜湊、總經假設、實驗設定）。只列事實，不改任何數值"""
    gov = ROOT / "knowledge" / "governance"
    con, cat, st = json.loads(read(gov / "contracts.json")), json.loads(read(gov / "catalog.json")), status()
    study_cfg, manifest = json.loads(read(EXP / "config.json"))["study"], json.loads(read(EXP / "manifest.json"))
    tw = read(ROOT / "data" / "tw.json")
    src = json.loads(read(ROOT / "knowledge" / "action_log.zh.json"))["macro_source"]
    d = {"asof": json.loads(tw)["asof"], "contract": {k: con[k] for k in ("version", "fields", "thresholds")},
         "gates": [{k: g[k] for k in ("name", "mode")} for g in con["gates"]],
         "versions": {"engine_sha": engine_sha(), "contract": con["version"], "contract_sha": sha16(read(gov / "contracts.json")),
                      "profiles_sha": sha16(read(ROOT / "knowledge" / "advisors.zh.json")), "tw_sha": sha16(tw),
                      "catalog_sha": sha16(read(gov / "catalog.json"))},
         "catalog": {"asof": cat["asof"], "count": cat["count"]},
         # 後台（日誌、虛擬帳戶、週考）與首頁預設用同一組人工核對的公布值（CR-066），三項的期別不同，分開寫
         "backend_macro": {**json.loads(macro_json()), "period": f"燈號 {src['light']}、PMI {src['pmi']}、利率 {src['rate']}"},
         "experiment": {**{k: study_cfg.get(k) for k in ("app_version", "paused", "reveal_key")},
                        "items_sha": manifest["items.v1.json"][:16], "engine_sha": manifest["engine_sha"]},
         "status": {"state": worst(st), "checked": st["checked"], "crosscheck": st.get("crosscheck", "")}}
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def monitor_json():
    """CR-034 互相監測：首頁只放摘要（班表、對帳成績、最近提醒、稽核紀錄），每日明細 days 不放進網頁"""
    p = ROOT / "data" / "monitor.json"
    if not p.exists():
        return "null"
    d = json.loads(read(p))
    d.pop("days", None)
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


# CR-038 大頁面變輕：這幾頁的大份資料不再塞進網頁，改成打開頁面後讀 web/data/ 的 JSON（publish_data 會放上去）
# 頁面 → [(模板裡的佔位符, 網站上的資料檔)]；資料檔內容由 PAGE_DATA 產生
DEFERRED = {"market.html": [("/*UNIVERSE*/", "universe.json"), ("/*HOLDINGS*/", "etf_holdings.json"), ("/*FIN*/", "financials.json")],
            "dividend.html": [("/*DIVIDENDS*/", "dividends.json"), ("/*UNIVERSE*/", "universe.json")],
            "desk.html": [("/*DESK*/", "desk.json"), ("/*BOOKS*/", "advisor_books.json"), ("/*MEMORY*/", "memory.json")]}
PAGE_DATA = {"universe.json": lambda: optional_json("universe.json", None),
             "etf_holdings.json": lambda: optional_json("etf_holdings.json", None),
             "financials.json": lambda: optional_json("financials.json", None),
             "dividends.json": lambda: optional_json("dividends.json", None),
             "desk.json": lambda: optional_json("desk.json", {"days": []}),
             "advisor_books.json": lambda: optional_json("advisor_books.json", None),
             "memory.json": lambda: memory_json()}
# 除權息頁要的每檔 [收盤, 產業／類型, s 股或 e ETF, 市場]
PX_JS = ('(u=>{const o={};for(const r of u.stock)o[r[0]]=[r[4],r[3],"s",r[2]];'
         'for(const r of u.etf)o[r[0]]=[r[4],r[3],"e",r[2]];o.asof=u.asof;return o})(/*UNIVERSE*/)')
# --bare（Claude Artifact 版）沒有 data/ 資料夾可讀，照舊把資料塞進網頁
INLINE_DATA = False
DATA_LOADER = ('<script>(function(){const F=%s,ready=new Promise(r=>document.readyState==="loading"?document.addEventListener("DOMContentLoaded",r):r());'
               'Promise.all([Promise.all(F.map(f=>fetch("data/"+f).then(r=>{if(!r.ok)throw new Error(f+" HTTP "+r.status);return r.json()}))),ready])'
               '.then(([d])=>{window.__D=Object.fromEntries(F.map((f,i)=>[f,d[i]]));const s=document.querySelector("script[data-deferred]"),n=document.createElement("script");'
               'n.textContent=s.textContent;s.replaceWith(n)})'
               '.catch(e=>{const p=document.createElement("p");p.className="box";p.setAttribute("role","alert");'
               'p.textContent="資料載入失敗（"+e.message+"），請重新整理頁面再試一次。";(document.getElementById("main")||document.body).prepend(p)})})();</script>\n')


def deferred(html, page):
    """CR-038：把模板裡的資料佔位符換成 __D["檔名"]，主程式先不執行（type=text/plain），由前面的小程式讀完資料再執行"""
    items = DEFERRED[page]
    if INLINE_DATA:
        for ph, f in items:
            html = html.replace(ph, PAGE_DATA[f]())
        return html
    k = html.index(items[0][0])
    i = html.rindex("<script>", 0, k)
    assert all(html.index(ph) > i and html.find("</script>", i) > html.index(ph) for ph, _ in items), page
    for ph, f in items:
        html = html.replace(ph, f'__D["{f}"]')
    return html[:i] + DATA_LOADER % json.dumps([f for _, f in items]) + '<script type="text/plain" data-deferred>' + html[i + len("<script>"):]


def macro_json():
    """林思遠用的預設總經條件與期別（CR-066）；首頁、模擬倉、理專考場共用 knowledge/action_log.zh.json 這一份"""
    cfg = json.loads(read(ROOT / "knowledge" / "action_log.zh.json"))
    return json.dumps({**cfg["macro"], "label": cfg["macro_source"]["label"], "checked": cfg["macro_source"]["checked"]},
                      ensure_ascii=False, separators=(",", ":"))


def optional_json(name, default):
    """還沒產生的資料檔（例如第一次每日更新前的晨報）用預設值，網站照樣能建置"""
    p = ROOT / "data" / name
    return json.dumps(json.loads(read(p)) if p.exists() else default, ensure_ascii=False, separators=(",", ":"))


def memory_json():
    """CR-029 理專記憶：data/memory/<理專>.json 合成一份給理專辦公室「員工檔案」分頁；還沒產生就給空的"""
    d = ROOT / "data" / "memory"
    out = {p.stem: json.loads(read(p)) for p in sorted(d.glob("*.json")) if p.stem != "index"} if d.exists() else {}
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def active_etfs():
    """模擬倉的主動型 ETF 練習區：全部主動式 ETF 的收盤（universe.json）＋前三大持股（etf_holdings.json）"""
    uni = json.loads(read(ROOT / "data" / "universe.json"))
    hold = json.loads(read(ROOT / "data" / "etf_holdings.json"))["etfs"]
    rows = []
    for c, n, mk, kind, close, chg, tv in uni["etf"]:
        if kind != "主動式" or not close:
            continue
        prev = close - chg
        h = hold.get(c, {})
        rows.append({"c": c, "n": n, "mk": mk, "p": close, "chg": round(chg / prev * 100, 2) if prev else 0.0,
                     "tv": tv, "h": h.get("h", [])[:3], "hd": h.get("hd", ""), "nh": h.get("n", 0)})
    rows.sort(key=lambda r: -r["tv"])
    return json.dumps({"asof": uni["asof"], "list": rows}, ensure_ascii=False, separators=(",", ":"))

def head(name, top, meta=None):
    """GitHub Pages 版的 <head>：基本設定、搜尋與分享資訊、圖示、安全設定，再接模板自己的字型與樣式

    meta=(標題, 摘要, 網址) 給 CR-020 的子資料夾頁面（每檔股票、每日存檔）用；這些頁面另加 <base> 讓相對連結指回網站根目錄
    """
    title, desc = meta[:2] if meta else META[name]
    url = meta[2] if meta else SITE_URL + ("" if name == "index.html" else name)
    gc = " https://gc.zgo.at" if GOATCOUNTER else ""
    gcd = f" https://{GOATCOUNTER}.goatcounter.com" if GOATCOUNTER else ""
    csp = (f"default-src 'self'; script-src 'self' 'unsafe-inline'{gc}"
           "; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com"
           f"; img-src 'self' data:{gcd}; connect-src 'self'{gcd}{' ' + DATAPIPE if name == 'study.html' and not experiment_paused() else ''}"
           f"; base-uri 'self' {SITE_URL}; form-action 'none'; object-src 'none'")
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME, "url": SITE_URL, "inLanguage": "zh-Hant",
          "description": META["index.html"][1],
          "author": {"@type": "Person", "name": "梁瑜庭", "url": "https://github.com/NINA-LIANG"}}
    rows = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">',
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">',
        '<meta name="referrer" content="strict-origin-when-cross-origin">',
        f"<title>{title}</title>",
        f'<meta name="description" content="{desc}">',
        f'<link rel="canonical" href="{url}">' if name not in UNLISTED else '<meta name="robots" content="noindex">',
        f'<base href="{SITE_URL}">' if name == "404.html" or meta else "",
        '<link rel="icon" href="favicon.svg" type="image/svg+xml">',
        '<link rel="icon" href="favicon-32.png" sizes="32x32" type="image/png">',
        '<link rel="apple-touch-icon" href="apple-touch-icon.png">',
        f'<link rel="alternate" type="application/atom+xml" title="{SITE_NAME}更新" href="{SITE_URL}{FEED}">',
        hreflang(name),
        '<meta name="theme-color" content="#fff7ef">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:site_name" content="{SITE_NAME}">',
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{desc}">',
        f'<meta property="og:url" content="{url}">',
        f'<meta property="og:image" content="{SITE_URL}{og_image(name, url)}">',
        f'<meta name="twitter:image" content="{SITE_URL}{og_image(name, url)}">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        f'<meta property="og:image:alt" content="{title}">',
        '<meta property="og:locale" content="zh_TW">',
        '<meta name="twitter:card" content="summary_large_image">',
        '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>',
        f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>' if name == "index.html" else "",
        (f'<script data-goatcounter="https://{GOATCOUNTER}.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>'
         if GOATCOUNTER else ""),
        # 模板開頭的 <title>、Artifact 專用 meta 換掉，其餘字型與樣式照搬
        re.sub(r"<title>.*?</title>\n?|<meta name=\"claude:[^>]*>\n?", "", top),
    ]
    return "\n".join(r for r in rows if r)


def og_name(name):
    """CR-023 每頁專屬分享卡的檔名（web/og/檔名.jpg）"""
    return name.removesuffix(".html").replace("/", "-")


def og_image(name, url):
    """這一頁用哪張分享卡：有專屬卡用專屬卡，股票頁與存檔頁用共用卡，都沒有就用全站的 og.png"""
    key = "s" if "/s/" in url else "day" if "/day/" in url else og_name(name)
    return f"og/{key}.jpg" if (WEB / "og" / f"{key}.jpg").exists() else "og.png"


def hreflang(name):
    """CR-023：有英文版的三頁，中英互相標明另一個語言的網址"""
    base = name.removeprefix("en/")
    if base not in EN:
        return ""
    return (f'<link rel="alternate" hreflang="zh-Hant" href="{SITE_URL}{base}">'
            f'<link rel="alternate" hreflang="en" href="{SITE_URL}en/{base}">'
            f'<link rel="alternate" hreflang="x-default" href="{SITE_URL}{base}">')


def en_pages():
    """CR-023 英文版三頁：英文導覽與頁尾，內容在 web/_en/；回傳 {相對路徑: 完整 HTML}"""
    exam_idx = optional_json("exam/index.json", None) if (ROOT / "data" / "exam" / "index.json").exists() else "null"
    nav = ('<nav class="ennav" aria-label="Site"><a class="brand" href="en/about.html">✨ Advisor Roundtable</a>'
           + "".join(f'<a href="en/{n}"{{cur_{n[:-5]}}}>{t}</a>' for n, t in (("about.html", "About"), ("charter.html", "Charter"), ("exam.html", "Weekly exam")))
           + '<a href="{zh}" lang="zh-Hant" hreflang="zh-Hant">中文版</a></nav>')
    css = (".ennav{display:flex;flex-wrap:wrap;align-items:center;gap:6px 16px;background:var(--card);border:2px solid var(--line);border-radius:22px;padding:8px 18px}"
           ".ennav a{color:var(--ink);text-decoration:none;min-height:32px;display:inline-flex;align-items:center}.ennav a[aria-current]{font-weight:700;text-decoration:underline}"
           ".ennav .brand{font-family:var(--f-display);font-size:18px;margin-right:auto}"
           ".note{background:#fffaf0;border:2px dashed #f3c47e;border-radius:16px;padding:10px 14px}"
           "main{display:flex;flex-direction:column;gap:18px}.box ol{margin:0;padding-left:1.4em}.box ol li{margin-bottom:8px}"
           "footer.enfoot{font-size:13px;color:var(--ink-soft);border-top:2px dashed var(--line);padding-top:12px}")
    out = {}
    for name, (title, desc) in EN.items():
        body = read(WEB / "_en" / name).replace("/*EXAMINDEX*/", exam_idx)
        n = nav.replace("{zh}", name)
        for k in EN:
            n = n.replace(f"{{cur_{k[:-5]}}}", ' aria-current="page"' if k == name else "")
        top = ('<link rel="preconnect" href="https://fonts.googleapis.com">\n'
               '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Huninn&display=swap">\n'
               f'<style>\n{read(WEB / "_base.css")}\n{css}\n</style>')
        page = (f'<div class="wrap">\n<a class="skip" href="{SITE_URL}en/{name}#main" style="position:absolute;left:-9999px">Skip to content</a>\n{n}\n'
                f'<main id="main" tabindex="-1">\n{body}\n</main>\n'
                f'<footer class="enfoot">{EN_DISCLAIMER} <span lang="zh-Hant">示範與教育用途，非投資建議。</span> <a href="en/charter.html">Charter</a> · <a href="corrections.html">Corrections (Chinese)</a> · '
                f'<a href="https://github.com/NINA-LIANG/advisor-roundtable" target="_blank" rel="noopener">Source on GitHub</a></footer>\n</div>')
        html = SHELL.format(head=head("en/" + name, top, (title, desc, f"{SITE_URL}en/{name}")), body=page)
        out["en/" + name] = (html.replace('<html lang="zh-Hant">', '<html lang="en">', 1)
                             .replace('content="zh_TW"', 'content="en_US"', 1))
    return out


def sitemap(names, asof):
    urls = "".join(f"<url><loc>{SITE_URL}{'' if n == 'index.html' else n}</loc>"
                   f"{f'<lastmod>{asof[n]}</lastmod>' if asof.get(n) else ''}</url>\n" for n in names)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{urls}</urlset>\n")


def read(path):
    return path.read_text(encoding="utf-8")


def same(rel, cur):
    """導覽入口 rel 是不是目前這頁：同一組合併頁（CR-035）的任何一個分頁都算"""
    return rel == cur or (cur in TAB_OF and TAB_OF[cur][1][0][0] == rel)


def tabbar(cur):
    """CR-035 合併頁頂端的分頁列：同組各頁互相切換，目前這頁標示 aria-current"""
    if cur not in TAB_OF:
        return ""
    name, items = TAB_OF[cur]
    links = "".join(
        f'<a href="{PAGE_URL[rel]}" target="_blank" rel="noopener"{" aria-current=\"page\"" if rel == cur else ""}>'
        f'<b><i aria-hidden="true">{ic}</i>{t}</b><small>{d}</small></a>' for rel, ic, t, d in items)
    return f'<nav class="tabbar" aria-label="{name}的分頁"><span class="tabname">{name}</span><div class="tabs">{links}</div></nav>'


def drawer(cur, counts):
    groups = []
    for g, sub, items in DRAWER:
        rows = "".join(
            f'<a href="{PAGE_URL[rel]}" target="_blank" rel="noopener"{" aria-current=\"page\"" if same(rel, cur) else ""}>'
            f'<i aria-hidden="true">{ic}</i><span>{t}</span><small>{counts.get(rel, "")}</small></a>' for rel, ic, t in items)
        groups.append(f'<div class="dgrp"><h4>{g}<small>{sub}</small></h4>{rows}</div>')
    return ('<div class="drawer-bg" hidden></div>'
            '<aside class="drawer" id="sitedrawer" aria-label="網站目錄" hidden>'
            '<div class="dhead"><span class="dlogo" aria-hidden="true">✨</span><div><b>理專圓桌</b><small>Advisor Roundtable</small></div>'
            '<button class="dclose" type="button" aria-label="關閉目錄">✕</button></div>'
            f'{"".join(groups)}<p class="dnote">示範與教育用途，非投資建議</p></aside>')


def sharebar(cur, url=None, title=None):
    """CR-019 分享列：LINE、Threads、Facebook、複製連結；網址帶 ?s= 標記來源（有開 GoatCounter 時看得到從哪裡分享來）"""
    if cur in UNLISTED:
        return ""
    url = url or SITE_URL + ("" if cur == "index.html" else cur)
    title = title or META[cur][0]
    q = lambda s: quote(f"{url}?s={s}", safe="")
    links = [("LINE", f"https://social-plugins.line.me/lineit/share?url={q('line')}"),
             ("Threads", f"https://www.threads.net/intent/post?text={quote(title + ' ', safe='')}{q('threads')}"),
             ("Facebook", f"https://www.facebook.com/sharer/sharer.php?u={q('fb')}")]
    a = "".join(f'<a href="{h}" target="_blank" rel="noopener">{t}</a>' for t, h in links)
    return (f'<div class="sharebar" data-url="{url}" data-title="{html_escape(title)}"><span>分享這一頁</span>{a}'
            '<button type="button" class="copy">複製連結</button></div>')


def chrome(html, cur, asof, basics, counts, share=None):
    """把共用導覽列、樣式、頁尾聲明與名詞提示放進頁面"""
    css = read(WEB / "_shared.css")
    menus = []
    for g, sub, items in DRAWER:
        here = any(same(rel, cur) for rel, _, _ in items)
        rows = "".join(
            f'<a href="{PAGE_URL[rel]}" target="_blank" rel="noopener"{" aria-current=\"page\"" if same(rel, cur) else ""}>'
            f'<i aria-hidden="true">{ic}</i>{t}</a>' for rel, ic, t in items)
        menus.append(f'<details class="dd"{" data-here" if here else ""}><summary>{MENU_LABEL[g]}</summary>'
                     f'<div class="ddm"><small>{sub}</small>{rows}</div></details>')
    badge = f'<span class="asofb" data-asof="{asof}" title="資料日期 {asof}">資料 {asof[5:]}</span>' if asof else ""
    nav = (f"<style>{css}</style>\n<a class=\"skip\" href=\"#main\">跳到主要內容</a>\n{drawer(cur, counts)}\n<nav class=\"sitenav\" aria-label=\"網站導覽\"><div class=\"navin\">"
           '<button class="navbtn" type="button" aria-controls="sitedrawer" aria-expanded="false" aria-label="打開目錄">☰</button>'
           f'<a class="brand" href="{PAGE_URL["index.html"]}" target="_blank" rel="noopener"{' aria-current="page"' if cur == "index.html" else ""}>✨ 理專圓桌</a>'
           f'<div class="menus">{"".join(menus)}</div>{badge}</div></nav>')
    gl = {"terms": basics["terms"], "url": PAGE_URL["learn.html"]}
    crisis = {**json.loads(read(ROOT / "knowledge" / "crisis.zh.json")), "url": PAGE_URL["help.html"]}
    crisis.pop("_note", None)
    foot = (f'{sharebar(cur, *(share or ()))}\n<footer class="sitefoot">{DISCLAIMER} <a href="{PAGE_URL["about.html"]}" target="_blank" rel="noopener">關於本站與資料來源</a>・<a href="{PAGE_URL["charter.html"]}" target="_blank" rel="noopener">理專憲章</a>・<a href="{PAGE_URL["corrections.html"]}" target="_blank" rel="noopener">勘誤紀錄</a>・<a href="{PAGE_URL["help.html"]}" target="_blank" rel="noopener">求助專線</a>・<a href="{PAGE_URL["feedback.html"]}" target="_blank" rel="noopener">意見箱</a>・<a href="{SITE_URL}{FEED}">RSS 訂閱</a>・<a href="{SITE_URL}en/{cur if cur in EN else 'about.html'}" lang="en" hreflang="en">English</a></footer>\n'
            f"<script>window.__GL__={json.dumps(gl, ensure_ascii=False, separators=(',', ':'))};window.__CRISIS__={json.dumps(crisis, ensure_ascii=False, separators=(',', ':'))};\n{read(WEB / '_shared.js')}</script>")
    assert "<!--SITE-NAV-->" in html and "<!--SITE-FOOT-->" in html, cur
    # 主內容地標：導覽列之後到外層容器結束（模板第一個頂層 </div>）
    i = html.index("<!--SITE-NAV-->")
    j = html.index("\n</div>", i)
    html = html[:i] + "<!--SITE-NAV-->\n<main id=\"main\" tabindex=\"-1\">" + tabbar(cur) + html[i + 15:j] + "\n</main>" + html[j:]
    return html.replace("<!--SITE-NAV-->", nav, 1).replace("<!--SITE-FOOT-->", foot, 1)


def pages():
    tw = read(ROOT / "data" / "tw.json").strip()
    profiles = read(ROOT / "knowledge" / "advisors.zh.json").strip()
    shelf = json.dumps(json.loads(read(ROOT / "knowledge" / "bookshelf.zh.json")), ensure_ascii=False)
    ins = json.loads(read(ROOT / "knowledge" / "insider.zh.json"))
    # CR-037：首頁只留風險屬性小測驗，內行筆記其他內容搬到 insider.html
    insider = json.dumps({"quiz": ins["quiz"]}, ensure_ascii=False)
    src = read(WEB / "index.template.html")
    index = (src.replace("/*KB*/", read(WEB / "kb.js").strip())
                .replace("/*TW*/", tw)
                .replace("/*PROFILES*/", profiles)
                .replace("/*INSIDER*/", insider)
                .replace("/*SHELF*/", shelf)
                .replace("/*MONITOR*/", monitor_json())
                .replace("/*GOV*/", governance_json())
                .replace("/*MACRO*/", macro_json())
                .replace("__ASOF__", json.loads(tw)["asof"]))
    # 模擬倉共用理專圓桌的資料與六位理專的規則
    shared = src[src.index("// ---------- 台股資料"):src.index("const TABS=")]
    sim = (read(WEB / "sim.template.html").replace("/*SHARED*/", shared)
           .replace("/*TW*/", tw).replace("/*PROFILES*/", profiles).replace("/*SHELF*/", shelf)
           .replace("/*ACTIVE*/", active_etfs()).replace("/*MACRO*/", macro_json()))
    rates = read(WEB / "rates.template.html").replace("/*RATES*/", json.dumps(
        json.loads(read(ROOT / "data" / "rates.json")), ensure_ascii=False, separators=(",", ":")))
    news = read(WEB / "news.template.html").replace("/*NEWS*/", json.dumps(
        json.loads(read(ROOT / "data" / "popular.json")), ensure_ascii=False, separators=(",", ":")))
    learn = read(WEB / "learn.template.html").replace("/*LEARN*/", json.dumps(
        json.loads(read(ROOT / "knowledge" / "basics.zh.json")), ensure_ascii=False, separators=(",", ":")))
    market = deferred(read(WEB / "market.template.html"), "market.html")
    uni = json.loads(read(ROOT / "data" / "universe.json"))
    # 每檔的收盤、產業／類型、股或 ETF、市場：瀏覽器從 universe.json 自己整理（CR-038，原本由這裡算好塞進網頁）
    dividend = deferred(read(WEB / "dividend.template.html").replace("/*PX*/", PX_JS), "dividend.html")
    # 關於本站：理專的名字、樣式從首頁的 ADVISORS 抓
    adv = [dict(zip(("key", "name", "emoji", "tape", "style"), m)) for m in re.findall(
        r'\{key:"(\w+)",name:"([^"]+)",emoji:"([^"]+)",tape:"([^"]+)".*?style:"([^"]+)"', src)]
    # 理專考場：跟模擬倉一樣共用首頁的資料與六位理專
    lab = (read(WEB / "lab.template.html").replace("/*SHARED*/", shared)
           .replace("/*TW*/", tw).replace("/*PROFILES*/", profiles).replace("/*SHELF*/", shelf).replace("/*MACRO*/", macro_json()))
    note = ("本站用 GoatCounter 計算瀏覽次數：不設 cookie、不追蹤個人，只記錄頁面、來源網站與裝置類型的總數。"
            if GOATCOUNTER else "本站目前沒有任何流量分析或追蹤程式。")
    about = (read(WEB / "about.template.html").replace("/*PROFILES*/", profiles).replace("<!--ANALYTICS-NOTE-->", note)
             .replace("/*ADVISORS*/", json.dumps(adv, ensure_ascii=False)))
    basics = json.loads(read(ROOT / "knowledge" / "basics.zh.json"))
    # 理專週考（CR-018）：最新一週的考卷與歷次成績；還沒考過時是 null
    exam_idx = json.loads(read(ROOT / "data" / "exam" / "index.json")) if (ROOT / "data" / "exam" / "index.json").exists() else None
    exam = json.loads(read(ROOT / "data" / "exam" / f"{exam_idx['latest']}.json")) if exam_idx else None
    kn_path = ROOT / "data" / "exam" / f"{exam_idx['latest']}-knowledge.json" if exam_idx else None
    exam_kn = json.loads(read(kn_path)) if kn_path and kn_path.exists() else None
    exam_review = exam_review_state()
    st = status()
    status_page = read(WEB / "status.template.html").replace("/*STATUS*/", json.dumps(st, ensure_ascii=False, separators=(",", ":")))
    asof = {"index.html": json.loads(tw)["asof"], "sim.html": json.loads(tw)["asof"],
            "rates.html": json.loads(read(ROOT / "data" / "rates.json")).get("asof", ""),
            "news.html": "",
            "learn.html": "", "market.html": uni["asof"],
            "dividend.html": json.loads(read(ROOT / "data" / "dividends.json"))["asof"], "about.html": "", "lab.html": json.loads(tw)["asof"],
            "status.html": "", "404.html": "", "study.html": "", "charter.html": "", "corrections.html": "", "kb.html": json.loads(read(ROOT / "knowledge" / "governance" / "catalog.json"))["asof"], "report.html": json.loads(read(ROOT / "data" / "morning_report.json"))["asof"] if (ROOT / "data" / "morning_report.json").exists() else "",
            "desk.html": json.loads(read(ROOT / "data" / "desk.json"))["asof"] if (ROOT / "data" / "desk.json").exists() else "",
            "exam.html": (exam or {}).get("asof", "")}
    out = {"study.html": study(), "index.html": index, "sim.html": sim, "rates.html": rates, "news.html": news, "learn.html": learn,
           "market.html": market, "dividend.html": dividend, "about.html": about, "lab.html": lab,
           "status.html": status_page, "404.html": read(WEB / "404.template.html"),
           "charter.html": read(WEB / "charter.template.html"),
           "corrections.html": read(WEB / "corrections.template.html").replace("/*CORRECTIONS*/", json.dumps(
               json.loads(read(ROOT / "knowledge" / "corrections.zh.json")), ensure_ascii=False, separators=(",", ":"))),
           "kb.html": read(WEB / "kb.template.html").replace("/*CATALOG*/", json.dumps(
               json.loads(read(ROOT / "knowledge" / "governance" / "catalog.json")), ensure_ascii=False, separators=(",", ":")))
                          .replace("/*TAXONOMY*/", json.dumps(json.loads(read(ROOT / "knowledge" / "governance" / "taxonomy.json")), ensure_ascii=False, separators=(",", ":")))
                          .replace("/*GOV*/", governance_json()),
           "report.html": read(WEB / "report.template.html").replace("/*REPORT*/", optional_json("morning_report.json", {"days": []}))
                          .replace("/*ACTIONLOG*/", optional_json("action_log.json", {})),
           "desk.html": deferred(read(WEB / "desk.template.html").replace("/*ADVISORS*/", json.dumps(adv, ensure_ascii=False)), "desk.html"),
           "exam.html": read(WEB / "exam.template.html").replace("/*EXAM*/", json.dumps(exam, ensure_ascii=False, separators=(",", ":")))
                        .replace("/*KNOWLEDGE*/", json.dumps(exam_kn, ensure_ascii=False, separators=(",", ":")))
                        .replace("/*EXAMINDEX*/", json.dumps(exam_idx, ensure_ascii=False, separators=(",", ":")))
                        .replace("/*ADVISORS*/", json.dumps(adv, ensure_ascii=False))
                        .replace("/*REVIEW*/", json.dumps(exam_review, ensure_ascii=False))}
    out.update(new_pages(st))
    for k in ("duty.html", "help.html", "feedback.html", "calendar.html", "class.html", "mood.html", "weekly.html", "academy.html", "discipline.html",
              "insider.html"):
        asof[k] = json.loads(optional_json("duty.json", {})).get("asof", "") if k == "duty.html" else ""
    div = json.loads(read(ROOT / "data" / "dividends.json"))
    counts = {"duty.html": "每日", "help.html": "", "feedback.html": "", "calendar.html": len(CAL_EVENTS()), "class.html": calendar_lessons.lessons()["total"], "mood.html": "6 種", "insider.html": "", "weekly.html": "每週", "academy.html": "", "discipline.html": "","learn.html": len(basics["terms"]), "news.html": "月刊",
              "market.html": f'{len(uni["stock"]) + len(uni["etf"]):,}',
              "dividend.html": sum(1 for e in div["up"] if e[0] >= div["asof"]),
              "rates.html": len(json.loads(read(ROOT / "data" / "rates.json"))["banks"]), "index.html": 6, "sim.html": "100萬", "lab.html": "48 題", "study.html": "30 分鐘", "charter.html": "v1.1", "kb.html": json.loads(read(ROOT / "knowledge" / "governance" / "catalog.json"))["count"], "report.html": "每日", "desk.html": "每日", "exam.html": "每週", "corrections.html": len(json.loads(read(ROOT / "knowledge" / "corrections.zh.json"))["items"]),
              "status.html": {"ok": "✅", "warn": "⚠️", "error": "❌"}[worst(st)]}
    # 實驗頁不套導覽列與頁尾：受試者不該在作答中跑去看理專圓桌的其他頁面
    CTX.update(basics=basics, counts=counts, adv=adv)
    return {k: v if k == "study.html" else chrome(v, k, asof[k], basics, counts) for k, v in out.items()}, asof


def tpl(name):
    """CR-019 起的新頁面：模板裡的 /*BASECSS*/ 換成共用底層樣式"""
    return read(WEB / name).replace("/*BASECSS*/", read(WEB / "_base.css"))


def new_pages(st):
    btn = (f'<a class="btn main" href="{html_escape(FEEDBACK_URL)}" target="_blank" rel="noopener">打開匿名意見表 ✍️</a>' if FEEDBACK_URL else
           '<span class="pill">意見表準備中</span> 在那之前，也可以到 <a href="https://github.com/NINA-LIANG/advisor-roundtable/issues" target="_blank" rel="noopener">GitHub</a> 留言（需要 GitHub 帳號，留言會公開）。')
    return {"duty.html": tpl("duty.template.html").replace("/*DUTY*/", optional_json("duty.json", None))
                         .replace("/*STATUS*/", json.dumps(st, ensure_ascii=False, separators=(",", ":"))),
            "help.html": tpl("help.template.html"),
            "calendar.html": tpl("calendar.template.html").replace("/*CALENDAR*/", json.dumps(
                {"events": CAL_EVENTS(), "ics": SITE_URL + "calendar.ics", "checked": json.loads(read(ROOT / "knowledge" / "calendar.zh.json"))["checked"]},
                ensure_ascii=False, separators=(",", ":"))),
            "mood.html": tpl("mood.template.html").replace("/*MOODS*/", json.dumps(moods(), ensure_ascii=False, separators=(",", ":"))),
            "weekly.html": tpl("weekly.template.html").replace("/*WEEKLY*/", json.dumps(weekly(), ensure_ascii=False, separators=(",", ":"))),
            "academy.html": academy(),
            "class.html": tpl("class.template.html").replace("/*LESSONS*/", json.dumps(calendar_lessons.lessons(), ensure_ascii=False, separators=(",", ":"))),
            "feedback.html": tpl("feedback.template.html").replace("<!--FEEDBACK-BUTTON-->", btn),
            "discipline.html": tpl("discipline.template.html").replace("/*PX*/", discipline_px()),
            "insider.html": insider_page()}


def insider_page():
    """CR-037 理專內行筆記：原本在首頁下半部的業內規矩與警訊、本站用語、理專書庫"""
    ins = json.loads(read(ROOT / "knowledge" / "insider.zh.json"))
    ins = {k: ins[k] for k in ("asof", "sections")}
    src = re.search(r"^const SRC=(\{.*\});\s*$", read(WEB / "kb.js"), re.M).group(1)
    return (tpl("insider.template.html").replace("/*INSIDER*/", json.dumps(ins, ensure_ascii=False, separators=(",", ":")))
            .replace("/*SRC*/", src).replace("/*ADVISORS*/", json.dumps(advisors_meta(), ensure_ascii=False)))


def discipline_px():
    """CR-024 我的投資紀律：每檔的名稱、收盤、產業或類型，給瀏覽器算持股市值"""
    uni = json.loads(read(ROOT / "data" / "universe.json"))
    s = {r[0]: [r[1], r[4], r[3], "s"] for r in uni["stock"] if r[4]}
    s.update({r[0]: [r[1], r[4], r[3], "e"] for r in uni["etf"] if r[4]})
    return json.dumps({"asof": uni["asof"], "s": s}, ensure_ascii=False, separators=(",", ":"))


def advisors_meta():
    """六位理專的名字、圖示、代表色（從首頁的 ADVISORS 抓，與關於本站同一份）"""
    src = read(WEB / "index.template.html")
    return [dict(zip(("key", "name", "emoji", "tape", "style"), m)) for m in re.findall(
        r'\{key:"(\w+)",name:"([^"]+)",emoji:"([^"]+)",tape:"([^"]+)".*?style:"([^"]+)"', src)]


def moods():
    """CR-022 心情對應：固定文字＋書庫裡對應的那本書"""
    m = json.loads(read(ROOT / "knowledge" / "moods.zh.json"))
    shelf = json.loads(read(ROOT / "knowledge" / "bookshelf.zh.json"))
    books = {b["code"]: b for k, v in shelf.items() if isinstance(v, list) for b in v}
    return {"moods": m["moods"], "books": {x["book"]: books[x["book"]] for x in m["moods"]}, "adv": advisors_meta()}


def weekly():
    """CR-022 理專週觀察：每日存檔依週整理成每人一段"""
    import weekly_notes
    A = {a["key"]: a for a in advisors_meta()}
    return [{"week": w["week"], "from": w["from"], "to": w["to"], "n": w["n"],
             "items": [{"name": a["name"], "emoji": A.get(k, {}).get("emoji", ""), "tape": A.get(k, {}).get("tape", "#f1e2d6"),
                        "text": weekly_notes.sentence(a)} for k, a in w["adv"].items()]} for w in weekly_notes.weeks()]


def exam_review_state():
    """CR-049：題型檔目前的 SHA 有沒有需求者審閱紀錄（和 scripts/weekly_exam.mjs 的 BP_SHA 同一種算法）"""
    import hashlib
    sha = hashlib.sha256((ROOT / "knowledge" / "exam" / "blueprints.zh.json").read_bytes()).hexdigest()[:16]
    rv = json.loads(read(ROOT / "knowledge" / "exam" / "review.zh.json")).get("reviews", [])
    hit = [r for r in rv if r.get("blueprint_sha") == sha and r.get("date")]
    return {"sha": sha, "reviewed": bool(hit), "last": hit[-1] if hit else (rv[-1] if rv else None)}


def academy():
    """CR-022 研究室：治理個案文章；數字依 repo 現況填入"""
    log = read(ROOT / "docs" / "變更紀錄.md")
    tests = sum(len(re.findall(r"^def test_", read(p), re.M)) for p in (ROOT / "tests").glob("test_*.py"))
    uni = json.loads(read(ROOT / "data" / "universe.json"))
    n_pages = len(META) - len(UNLISTED) + len(uni["stock"]) + len(uni["etf"]) + len(list((ROOT / "data" / "archive").glob("*.json")))
    return (tpl("academy.template.html").replace("__CR_N__", str(len(re.findall(r"^\| CR-\d{3} \|", log, re.M))))
            .replace("__ERR_N__", str(len(json.loads(read(ROOT / "knowledge" / "corrections.zh.json"))["items"])))
            .replace("__TEST_N__", str(tests)).replace("__PAGE_N__", f"{n_pages:,}")
            .replace("__ASOF__", datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")))


def feed(limit=40):
    """CR-019 RSS（Atom）：每天的晨報與辦公室日誌、每週週考、每一筆勘誤，最新的在前"""
    def js(name, default):
        return json.loads(optional_json(name, default))
    items = []
    rep_days = {d["asof"]: d for d in js("morning_report.json", {"days": []})["days"]}
    for d in js("desk.json", {"days": []})["days"]:
        r = rep_days.get(d["asof"])
        bad = sum(1 for a in (r or {}).get("advisors", {}).values() for v in a.get("checks", {}).values() if str(v).startswith("✗"))
        summary = f"六位理專今天看了 {d.get('n', 0)} 檔，寫了工作日誌與圓桌對話。" + (f"晨報檢查有 {bad} 個 ✗。" if r and bad else "晨報檢查全部通過。" if r else "")
        items.append((d["asof"], f"{d['asof']} 理專晨報與辦公室日誌", page_link(d["asof"]), summary))
    idx = js("exam/index.json", {"weeks": []}) if (ROOT / "data" / "exam" / "index.json").exists() else {"weeks": []}
    for w in idx.get("weeks", []):
        items.append((w.get("asof", ""), f"理專週考 {w['week']}", SITE_URL + "exam.html", "六位理專本週的專業考核成績與錯題檢討。"))
    for e in json.loads(read(ROOT / "knowledge" / "corrections.zh.json"))["items"]:
        items.append((e["fixed"], f"勘誤 {e['id']}：{e['page']}", SITE_URL + "corrections.html#" + e["id"], e["wrong"]))
    items = sorted((i for i in items if i[0]), key=lambda i: i[0], reverse=True)[:limit]
    now = items[0][0] if items else datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ent = "".join(
        f"<entry><title>{html_escape(t)}</title><link href=\"{html_escape(u)}\"/><id>{html_escape(u)}#{d}</id>"
        f"<updated>{d}T20:00:00+08:00</updated><summary>{html_escape(s)}</summary></entry>\n" for d, t, u, s in items)
    return ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">\n'
            f"<title>{SITE_NAME}</title><subtitle>{html_escape(META['index.html'][1])}</subtitle>\n"
            f'<link href="{SITE_URL}"/><link rel="self" href="{SITE_URL}{FEED}"/><id>{SITE_URL}</id>\n'
            f"<updated>{now}T20:00:00+08:00</updated><author><name>{SITE_NAME}</name></author>\n{ent}</feed>\n")


def page_link(day):
    """某一天的晨報與日誌在哪裡看：CR-020 每日存檔頁"""
    return f"{SITE_URL}day/{day}.html"


def study():
    """論文實驗頁：嵌入凍結題庫（正式題不含答案）、問卷與研究設定；題庫還沒產生時 ITEMS 是 null"""
    items_path = EXP / "items.v1.json"
    items = read(items_path) if items_path.exists() else "null"
    cfg = json.loads(read(EXP / "config.json"))["study"]
    manifest = json.loads(read(EXP / "manifest.json")) if (EXP / "manifest.json").exists() else {}
    data = {"config": cfg, "surveys": json.loads(read(EXP / "surveys.zh.json")), "items_sha": manifest.get("items.v1.json", "")}
    return (read(WEB / "study.template.html").replace("/*ITEMS*/", json.dumps(json.loads(items), ensure_ascii=False, separators=(",", ":")))
            .replace("/*STUDY*/", json.dumps(data, ensure_ascii=False, separators=(",", ":"))))


def status():
    """每日更新時由 validate_data.py --status 寫出（含各抓取步驟成敗）；本機建置沒有這個檔就當場檢查"""
    path = ROOT / "data" / "status.json"
    return json.loads(read(path)) if path.exists() else validate()[2]


def worst(st):
    states = {d["state"] for d in st["datasets"]}
    return "error" if "error" in states or not st["ok"] else "warn" if "warn" in states else "ok"


def publish_data():
    """把網頁用到的資料也放上 Pages（web/data/），當成公開的唯讀 API；不進 git，每次建置重新複製"""
    dest = WEB / "data"
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir()
    for _, fname, *_ in DATASETS:
        shutil.copy2(ROOT / "data" / fname, dest / fname)
    (dest / "status.json").write_text(json.dumps(status(), ensure_ascii=False, indent=1), encoding="utf-8")
    # CR-038：大頁面另外讀的資料（壓成一行；與上面同名的檔案內容相同，只是去掉縮排）
    for f, make in PAGE_DATA.items():
        (dest / f).write_text(make(), encoding="utf-8")
    print(f"ok  web/data/（{len(set(f for _, f, *_ in DATASETS) | set(PAGE_DATA)) + 1} 個 JSON）")


def stop_on(errors, when):
    """契約檢查有錯就停：印出每一項，結束碼 1，後面的步驟不會發佈"""
    for e in errors:
        print(f"::error::{e}")
    if errors:
        sys.exit(f"{when}契約檢查沒過（{len(errors)} 項），停止建置")


def main():
    global INLINE_DATA
    stop_on(contracts.check_all(ROOT), "建置前")
    INLINE_DATA = len(sys.argv) == 3 and sys.argv[1] == "--bare"
    out, asof = pages()
    if len(sys.argv) == 3 and sys.argv[1] == "--bare":
        dest = Path(sys.argv[2])
        for name, html in out.items():
            if name in ("404.html", "status.html", "study.html", "charter.html", "corrections.html", "report.html", "desk.html", "kb.html", "exam.html",
                        "duty.html", "help.html", "feedback.html", "calendar.html", "class.html", "mood.html", "weekly.html", "academy.html",
                        "discipline.html", "insider.html"):
                continue
            (dest / name).write_text(html, encoding="utf-8")
            print(f"ok  {dest / name}")
        return
    for name, html in out.items():
        for url, rel in ARTIFACT_URLS.items():
            html = html.replace(f'href="{url}" target="_blank" rel="noopener"', f'href="{rel}"').replace(url, rel)
        # 模板開頭到第一個 </style> 是字型與樣式，搬進 <head>
        k = html.index("</style>") + len("</style>")
        (WEB / name).write_text(SHELL.format(head=head(name, html[:k]), body=html[k:].lstrip("\n")), encoding="utf-8")
        print(f"ok  web/{name}")
    (WEB / "en").mkdir(exist_ok=True)
    for rel, html in en_pages().items():
        (WEB / rel).write_text(html, encoding="utf-8")
        print(f"ok  web/{rel}")
    pub = [n for n in out if n not in UNLISTED] + ["en/" + n for n in EN]
    (WEB / "sitemap.xml").write_text(sitemap(pub, asof), encoding="utf-8")
    # CR-020：每檔股票／ETF、每日存檔各一頁（放子資料夾、不進 git，每次建置重新產生）；另列在 sitemap-pages.xml
    import site_pages
    sub = site_pages.build_all(CTX["adv"])
    for d in ("s", "day"):
        shutil.rmtree(WEB / d, ignore_errors=True)
    # 兩千多頁共用的樣式與程式抽成 assets/ 兩個檔，每頁只留連結（否則每頁多 30 KB、全部約 100 MB）
    assets = WEB / "assets"
    shutil.rmtree(assets, ignore_errors=True)
    assets.mkdir()
    shared_css, shared_js = read(WEB / "_shared.css"), read(WEB / "_shared.js")
    sub_css = re.search(r"<style>\n(.*?)</style>", site_pages.shell(""), re.S).group(1)
    (assets / "site.css").write_text(sub_css + "\n" + shared_css, encoding="utf-8")
    js_done = False
    for rel, (title, desc, cur, asof_d, body) in sub.items():
        url = SITE_URL + rel.removesuffix("index.html")
        html = chrome(body, cur, asof_d, CTX["basics"], CTX["counts"], share=(url, title))
        for u, r in ARTIFACT_URLS.items():
            html = html.replace(f'href="{u}" target="_blank" rel="noopener"', f'href="{r}"').replace(u, r)
        html = html.replace('href="#main"', f'href="{url}#main"')
        html = html.replace(f"<style>\n{sub_css}</style>", '<link rel="stylesheet" href="assets/site.css">', 1)
        html = html.replace(f"<style>{shared_css}</style>", "", 1)
        m = re.search(r"<script>(window\.__GL__=.*?);\n" + re.escape(shared_js) + "</script>", html, re.S)
        if not js_done:
            (assets / "site.js").write_text(m.group(1) + ";\n" + shared_js, encoding="utf-8")
            js_done = True
        html = html[:m.start()] + '<script src="assets/site.js"></script>' + html[m.end():]
        k = html.index('href="assets/site.css">') + len('href="assets/site.css">')
        dest = WEB / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(SHELL.format(head=head(cur, html[:k], (title, desc, url)), body=html[k:].lstrip("\n")), encoding="utf-8")
    (WEB / "sitemap-pages.xml").write_text(sitemap(list(sub), {k: v[3] for k, v in sub.items()}).replace(
        f"<loc>{SITE_URL}s/index.html<", f"<loc>{SITE_URL}s/<").replace(f"<loc>{SITE_URL}day/index.html<", f"<loc>{SITE_URL}day/<"), encoding="utf-8")
    print(f"ok  web/s/、web/day/（{len(sub)} 頁）、web/sitemap-pages.xml")
    (WEB / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}sitemap.xml\nSitemap: {SITE_URL}sitemap-pages.xml\n", encoding="utf-8")
    print("ok  web/sitemap.xml, web/robots.txt")
    (WEB / FEED).write_text(feed(), encoding="utf-8")
    (WEB / "calendar.ics").write_text(calendar_lessons.ics(CAL_EVENTS()), encoding="utf-8", newline="")
    print(f"ok  web/{FEED}")
    publish_data()
    # 揭曉用的答案檔（真實股票、日期與答案）只在 config 的 reveal_key 打開後才放上網站；
    # 收資料期間放著，受試者從網址就能下載答案，正式題等於沒有遮蔽
    key, pub_key = EXP / "key.v1.json", WEB / "study-key.json"
    if key.exists() and json.loads(read(EXP / "config.json"))["study"].get("reveal_key"):
        shutil.copy2(key, pub_key)
        print("ok  web/study-key.json")
    elif pub_key.exists():
        pub_key.unlink()
        print("rm  web/study-key.json（收資料期間不公布答案）")
    stop_on(contracts.check_public(WEB), "建置後")
    print("ok  發佈前契約檢查")


if __name__ == "__main__" and "--exam-sha" in sys.argv:
    print(exam_review_state()["sha"])
    sys.exit(0)

if __name__ == "__main__":
    main()
