"""發佈前契約檢查（CR-057～CR-059）：把「有問題就停」的規則集中在這裡，CI、每日更新與 build_site.py 共用。

每個 check_* 都是純函式，回傳錯誤訊息清單，空清單代表通過：
  check_advisors    六位理專的輸出契約：看得到與看不到的欄位合起來要等於全部欄位，契約文字不得夾帶分數或數值
  check_sources     授權：能進 AI 的只有公有領域來源；概念卡只能引用這些來源
  check_catalog     文件庫代號：唯一、流水號不跳號（停用的要登記）、數量一致
  check_experiment  凍結題庫的 SHA-256、版本鎖，以及 paused、reveal_key、storage 的設定是否合理
  check_tracked     私有路徑、答案檔、金鑰檔沒有被提交
  check_public      建置後的 web/ 沒有答案檔、受限代號或私有檔案
只負責擋，不修正、不補值。資料是否合理由 validate_data.py 檢查。

用法：python scripts/contracts.py                     檢查儲存庫
      python scripts/contracts.py --base origin/main  另外比對 base：凍結資產有沒有改了內容卻沒改版本、代號有沒有被刪掉
      python scripts/contracts.py --public web        檢查建置結果
      python scripts/contracts.py --lock              新的 app_version 第一次凍結時，把目前內容的雜湊加進版本鎖（已有的版本不能改）
"""
import hashlib
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADVISORS = ("tech", "macro", "value", "mom", "quant", "div")
CONTRACT_KEYS = {"basis", "required", "not_applicable", "macro_dependent", "clipped"}
MACRO_FIELDS = {"light", "rate", "pmi"}
FIGURE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|％|元|倍|分|檔)|\d+\.\d+")
FROZEN = ("items.v1.json", "key.v1.json", "panel.json")
LOCKED = FROZEN + ("surveys.zh.json", "macro_2023_2024.csv")
PRIVATE = re.compile(r"(^|/)(kb-private|experiment-private)/|(^|/)study-key\.json$|(^|/)catalog_full\.json$|(^|/)\.env(\.|$)|\.pem$")
PUBLIC_NAMES = {"key.v1.json", "panel.json", "catalog_full.json", "pids.csv"}
RESTRICTED = re.compile(r"RST-[A-Z]{3}-\d{1,3}")


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


# ---------- 六位理專 ----------
def check_advisors(adv, con):
    err, every = [], set(con["fields"])
    for k in ADVISORS:
        a = adv.get(k) or {}
        c = a.get("contract")
        if not isinstance(c, dict):
            err.append(f"advisors.zh.json 的 {k} 沒有 contract")
            continue
        if set(c) != CONTRACT_KEYS:
            err.append(f"{k}.contract 的欄位不對：多了 {sorted(set(c) - CONTRACT_KEYS)}、少了 {sorted(CONTRACT_KEYS - set(c))}")
            continue
        seen = set(a.get("fields", []))
        hidden = [f for b in c["clipped"] for f in b.get("fields", [])]
        if seen - every:
            err.append(f"{k}.fields 有沒定義的欄位：{sorted(seen - every)}")
        if len(hidden) != len(set(hidden)) or seen & set(hidden):
            err.append(f"{k} 的盲區欄位重複，或同時出現在 fields：{sorted(seen & set(hidden))}")
        if seen | set(hidden) != every:
            err.append(f"{k} 的欄位沒有交代完整：{sorted(every ^ (seen | set(hidden)))}")
        if not c["required"] or set(c["required"]) - seen:
            err.append(f"{k}.contract.required 要是 fields 的一部分：{sorted(set(c['required']) - seen)}")
        if set(c["not_applicable"]) - {"stock", "etf"}:
            err.append(f"{k}.contract.not_applicable 只能是 stock 或 etf")
        if c["macro_dependent"] is not bool(seen & MACRO_FIELDS):
            err.append(f"{k}.contract.macro_dependent 和 fields 不一致")
        texts = [c["basis"], *(b.get("effect") for b in c["clipped"])]
        if not all(isinstance(t, str) and t.strip() for t in texts):
            err.append(f"{k}.contract 的說明文字不能空白")
        elif any(FIGURE.search(t) for t in texts):
            err.append(f"{k}.contract 的說明文字不得寫數值，數字只能由規則程式產生")
    return err


# ---------- 授權 ----------
def check_sources(src, concepts=None):
    err, ids = [], set()
    banned = {(e.get("title") or "").strip().lower() for e in src.get("read_only", [])}
    for e in src.get("ingest", []):
        name, lic = e.get("title", "?"), e.get("license", "")
        if "public domain" not in lic.lower() or re.search(r"\bCC\b|BY-NC|OpenStax|禁止", lic, re.I):
            err.append(f"sources.json 的 ingest 只收公有領域：{name}（{lic or '沒有授權說明'}）")
        if name.strip().lower() in banned or "openstax" in json.dumps(e, ensure_ascii=False).lower():
            err.append(f"sources.json：{name} 只能給人閱讀，不能放進 ingest")
        if not e.get("id") or e["id"] in ids:
            err.append(f"sources.json 的來源代號缺漏或重複：{name}")
        ids.add(e.get("id"))
    for k, cards in (concepts or {}).items():
        for c in cards if isinstance(cards, list) else []:
            bad = set(c.get("related", [])) - ids
            if bad:
                err.append(f"概念卡 {c.get('code')} 引用了未授權的來源：{sorted(bad)}")
    return err


# ---------- 文件庫代號 ----------
def check_catalog(cat, retired=()):
    err, groups, codes = [], defaultdict(list), [u["code"] for u in cat["units"]]
    for c in sorted({c for c in codes if codes.count(c) > 1}):
        err.append(f"代號重複：{c}")
    if cat.get("count") != len(codes):
        err.append(f"catalog.json 的 count 是 {cat.get('count')}，實際 {len(codes)} 個單元")
    for c in sorted(set(codes) & set(retired)):
        err.append(f"代號 {c} 已停用，不能重複使用")
    for c in codes:
        head, n = c.rsplit("-", 1)
        # 變更單號碼由多條分支同時取用，允許跳號，只要求唯一
        if n.isdigit() and head != "GOV-CR":
            groups[head].append(int(n))
    for head, ns in groups.items():
        miss = [f"{head}-{i:02d}" for i in range(1, max(ns) + 1) if i not in ns and f"{head}-{i:02d}" not in retired]
        if miss:
            err.append(f"流水號跳號：{'、'.join(miss)}。刪除條目時請把代號登記到 taxonomy.json 的 retired")
    return err


def removed_codes(old, new, retired=()):
    gone = {u["code"] for u in old["units"]} - {u["code"] for u in new["units"]} - set(retired)
    return [f"代號 {c} 被刪掉但沒有登記到 taxonomy.json 的 retired" for c in sorted(gone)]


# ---------- 論文實驗 ----------
def fingerprint(read):
    """一個 app_version 對應的實驗內容；read(檔名) → bytes 或 None"""
    cfg = json.loads(read("config.json") or b"{}")
    fp = {n: sha(b) if (b := read(n)) is not None else "" for n in LOCKED}
    fp["config.items"] = sha(json.dumps(cfg.get("items"), ensure_ascii=False, sort_keys=True).encode())
    return cfg.get("study", {}).get("app_version"), fp


def reader(exp):
    return lambda n: (Path(exp) / n).read_bytes() if (Path(exp) / n).exists() else None


def check_experiment(exp):
    exp, err = Path(exp), []
    man, study = load(exp / "manifest.json"), load(exp / "config.json")["study"]
    for n in FROZEN:
        b = reader(exp)(n)
        if b is None:
            err.append(f"凍結檔案不見了：{n}")
        elif sha(b) != man.get(n):
            err.append(f"{n} 的 SHA-256 和 manifest.json 不同，凍結題庫被改過")
    items = load(exp / "items.v1.json") if (exp / "items.v1.json").exists() else {}
    if items and items.get("engine_sha") != man.get("engine_sha"):
        err.append("items.v1.json 的 engine_sha 和 manifest.json 不同")
    ver, fp = fingerprint(reader(exp))
    lock = load(exp / "version_lock.json")["versions"].get(ver)
    if lock is None:
        err.append(f"app_version {ver} 沒有版本鎖，請執行 python scripts/contracts.py --lock")
    elif lock != fp:
        diff = "、".join(k for k in fp if fp[k] != lock.get(k))
        err.append(f"{diff} 改了，但 app_version 仍是 {ver}；請改版本號，不同版本的作答不可合併分析")
    for k in ("paused", "reveal_key"):
        if not isinstance(study.get(k), bool):
            err.append(f"config.json 的 {k} 要是 true 或 false")
    storage = study.get("storage")
    if not isinstance(storage, str) or not storage.strip():
        err.append("config.json 的 storage 不能空白，同意書會照這一欄顯示")
    if study.get("paused") is False:
        if "【" in str(storage):
            err.append("重新開放前，storage 要改成 DataPipe 後台實際的儲存位置")
        err += [f"重新開放前要填 {k}（倫理審查）" for k in ("rec_approval", "rec_contact") if not study.get(k)]
        if study.get("reveal_key") is True:
            err.append("收資料期間 reveal_key 要是 false，否則受試者能下載答案")
    return err


def frozen_changes(old, new):
    """old、new 都是 read(檔名) → bytes；內容改了而 app_version 沒改就是靜默改寫"""
    (v0, f0), (v1, f1) = fingerprint(old), fingerprint(new)
    if v0 != v1:
        return []
    return [f"{k} 和 base 不同，但 app_version 仍是 {v1}（凍結資產不得靜默改寫）" for k in f1 if f0[k] != f1[k]]


# ---------- 私有路徑與公開輸出 ----------
def check_tracked(files=None):
    if files is None:
        r = subprocess.run(["git", "-c", "core.quotePath=false", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
        files = r.stdout.splitlines()
    return [f"不能提交的檔案：{f}" for f in files if PRIVATE.search(f)]


def check_public(web, root=ROOT):
    web, err = Path(web), []
    exp = root / "knowledge" / "experiment"
    reveal = load(exp / "config.json")["study"].get("reveal_key") is True
    for p in sorted(web.rglob("*")):
        rel = p.relative_to(web).as_posix()
        if p.name in PUBLIC_NAMES or (PRIVATE.search(rel) and not (reveal and rel == "study-key.json")):
            err.append(f"公開資料夾出現不該發佈的檔案：{rel}")
    for p in [*web.glob("*.html"), *web.glob("data/*.json")]:
        hit = RESTRICTED.search(p.read_text(encoding="utf-8"))
        if hit:
            err.append(f"{p.name} 出現受限文件代號 {hit.group()}")
    study = web / "study.html"
    if study.exists() and (exp / "key.v1.json").exists():
        html = study.read_text(encoding="utf-8")
        names = [v["name"] for q, v in load(exp / "key.v1.json")["items"].items() if not q.startswith("練習")]
        if any(n in html for n in names):
            err.append("study.html 出現正式題的股票名稱")
    return err


# ---------- 全部 ----------
def check_all(root=ROOT):
    k = Path(root) / "knowledge"
    g = k / "governance"
    err = check_advisors(load(k / "advisors.zh.json"), load(g / "contracts.json"))
    err += check_sources(load(k / "sources.json"), load(k / "concepts.zh.json"))
    err += check_catalog(load(g / "catalog.json"), load(g / "taxonomy.json").get("retired", []))
    err += check_experiment(k / "experiment")
    return err + check_tracked()


def check_base(base):
    def old(path):
        r = subprocess.run(["git", "show", f"{base}:{path}"], cwd=ROOT, capture_output=True)
        return r.stdout if r.returncode == 0 else None
    if subprocess.run(["git", "rev-parse", "--verify", "-q", f"{base}^{{commit}}"], cwd=ROOT, capture_output=True).returncode:
        return [f"找不到比對的版本 {base}"]
    exp, cat = "knowledge/experiment/", "knowledge/governance/catalog.json"
    err = frozen_changes(lambda n: old(exp + n), reader(ROOT / exp)) if old(exp + "config.json") else []
    locks = old(exp + "version_lock.json")
    if locks:
        now = load(ROOT / exp / "version_lock.json")["versions"]
        err += [f"版本鎖 {v} 已經凍結，不能修改或刪除" for v, f in json.loads(locks)["versions"].items() if now.get(v) != f]
    if old(cat):
        err += removed_codes(json.loads(old(cat)), load(ROOT / cat), load(ROOT / "knowledge/governance/taxonomy.json").get("retired", []))
    return err


def add_lock():
    p = ROOT / "knowledge" / "experiment" / "version_lock.json"
    d = load(p) if p.exists() else {"_note": "每個 app_version 凍結時的內容雜湊（CR-058）。內容改了就要改 app_version 並新增一筆；已有的版本不能改。由 scripts/contracts.py --lock 產生。", "versions": {}}
    ver, fp = fingerprint(reader(p.parent))
    if d["versions"].get(ver, fp) != fp:
        sys.exit(f"✗ {ver} 已經凍結而且內容不同，請先改 config.json 的 app_version")
    d["versions"][ver] = fp
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"ok  版本鎖 {ver}")


def main():
    args = sys.argv[1:]
    if "--lock" in args:
        return add_lock()
    if "--public" in args:
        err = check_public(args[args.index("--public") + 1])
    else:
        err = check_all()
        if "--base" in args:
            err += check_base(args[args.index("--base") + 1])
    for e in err:
        print(f"::error::{e}")
    if err:
        sys.exit(1)
    print("ok  發佈前契約檢查全部通過")


if __name__ == "__main__":
    main()
