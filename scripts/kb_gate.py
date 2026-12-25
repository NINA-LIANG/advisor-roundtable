"""文件庫的權限過濾與出處驗證閘門（CR-016；論文第三章 3-5-3，條件三）。

兩件事都由程式決定，不靠語言模型自己遵守：
1. 權限過濾 allowed_units()：依查詢者的角色（與分區）只留下他有權取得的段落；預設拒絕，
   段落的 roles 沒列到的角色一律排除。檢索要在這一步之後才做，無權的段落不會交給模型。
2. 出處驗證閘門 gate()：模型回答後檢查三件事，全部通過才放行，否則換成固定的拒答文字。
   (1) 回答至少附一個段落代號；(2) 所附代號都在這次檢索取回的段落裡；(3) 查詢者有權取得那些段落。
   另外檢索結果本身若含無權段落，模型已經讀到內容，一律拒答（CR-058）。
   代號先統一寫法再比對（全形、小寫、各種連字號、零寬字元），避免換個寫法就繞過檢查。
   閘門只檢查出處存在與權限，不判斷內容對不對。

用法（命令列）：
  python scripts/kb_gate.py --role external --retrieved INS-LAW-01,INS-LAW-03 --answer 回答.txt
  python scripts/kb_gate.py --role staff --partition tech --list   列出這個角色看得到的段落代號
  python scripts/kb_gate.py --role external --instructions         印出要給模型的 system／developer 指令
結束碼：0 放行、1 目錄或參數有錯、2 拒答。
研究者電腦上有 kb-private/catalog_full.json（含受限文件）時優先讀它，否則讀公開的 catalog.json。
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "knowledge" / "governance" / "catalog.json"
FULL = ROOT / "kb-private" / "catalog_full.json"
CONTRACTS = ROOT / "knowledge" / "governance" / "contracts.json"
ROLES = json.loads((ROOT / "knowledge" / "governance" / "roles.json").read_text(encoding="utf-8"))
TAXONOMY = json.loads((ROOT / "knowledge" / "governance" / "taxonomy.json").read_text(encoding="utf-8"))
REFUSAL = ROLES["refusal"]
# 前後用「不是英數字」判斷邊界：\\b 把中文字也當成字母，「依GOV-CR-015規定」會整個漏掉。
# 本庫的類別代碼不分大小寫、連字號旁可有空白；其他三段式大寫代號（可能是捏造的）只認標準寫法，
# 這樣 day-to-day 之類的英文不會被誤認
_KNOWN = "|".join(c["code"] for c in TAXONOMY["categories"])
CITE = re.compile(rf"(?<![A-Za-z0-9])(?:(?i:(?:{_KNOWN})\s*-\s*[A-Z0-9]{{2,3}}\s*-\s*[A-Z0-9]{{1,3}})|[A-Z]{{3}}-[A-Z0-9]{{2,3}}-[A-Z0-9]{{1,3}})(?![A-Za-z0-9])")
DASHES = re.compile("[\u2010-\u2015\u2043\u2212\u30fc\ufe58\ufe63\uff0d]")
ROLE_IDS = {r["id"] for r in ROLES["roles"]}
SENS_ROLES = {s["name"]: set(s["roles"]) for s in ROLES["sensitivity"]}


def load_catalog(path=None):
    p = Path(path) if path else (FULL if FULL.exists() else PUBLIC)
    units = json.loads(p.read_text(encoding="utf-8"))["units"]
    out = {}
    for u in units:
        if u["code"] in out:
            raise ValueError(f"目錄有重複的代號 {u['code']}，後面的會蓋掉前面的權限設定")
        if u.get("sensitivity") not in SENS_ROLES:
            raise ValueError(f"{u['code']} 的敏感等級沒有定義：{u.get('sensitivity')!r}")
        out[u["code"]] = u
    return out


def can_read(unit, role, partition=None):
    """預設拒絕：角色要列在 roles 裡；分區限定的段落，業務分區人員只能讀自己分區的（管理者不受限）"""
    if role not in ROLE_IDS or role not in unit.get("roles", []):
        return False
    # roles 寫得比敏感等級寬時，以敏感等級為準（兩邊都允許才給）
    if "sensitivity" in unit and role not in SENS_ROLES.get(unit["sensitivity"], ()):
        return False
    if unit.get("partition") and role != "admin":
        return partition == unit["partition"]
    return True


def allowed_units(catalog, role, partition=None):
    return {c: u for c, u in catalog.items() if can_read(u, role, partition)}


def normalize(text):
    """統一寫法：全形轉半形、去掉看不見的格式字元、各種橫線都當成連字號"""
    t = unicodedata.normalize("NFKC", DASHES.sub("-", text or ""))
    return DASHES.sub("-", "".join(c for c in t if unicodedata.category(c) != "Cf"))


def cited(answer):
    return list(dict.fromkeys(re.sub(r"\s", "", c).upper() for c in CITE.findall(normalize(answer))))


def instructions(role, partition=None):
    """給語言模型的指令，文字以 contracts.json 為準；不含受限文件的代號或標題"""
    if role not in ROLE_IDS:
        raise ValueError(f"沒有這個角色：{role}")
    c = json.loads(CONTRACTS.read_text(encoding="utf-8"))["instructions"]["kb_gate"]
    name = next(r["name"] for r in ROLES["roles"] if r["id"] == role)
    fill = {"{role}": name, "{partition}": f"（分區 {partition}）" if partition else "", "{refusal}": REFUSAL}

    def text(lines):
        t = "\n".join(lines)
        for k, v in fill.items():
            t = t.replace(k, v)
        return t
    return {"system": text(c["system"]), "developer": text(c["developer"])}


def gate(answer, retrieved, role, catalog, partition=None):
    """回傳 {"ok": bool, "codes": [機器讀的原因代碼], "reasons": [...], "cited": [...], "final": 送給使用者的文字}

    reasons 會寫出受限文件的代號，只給管理者看，不要顯示給查詢者；查詢者只看 final。
    """
    codes = cited(answer)
    reasons, why = [], []
    if not codes:
        reasons.append("回答沒有附任何段落代號")
        why.append("NO_CITATION")
    missing = [c for c in codes if c not in set(retrieved)]
    if missing:
        reasons.append("所附代號不在這次檢索取回的段落中：" + "、".join(missing))
        why.append("NOT_RETRIEVED")
    denied = [c for c in codes if c not in catalog or not can_read(catalog[c], role, partition)]
    if denied:
        reasons.append("查詢者無權取得（或文件庫中沒有）：" + "、".join(denied))
        why.append("FORBIDDEN")
    leaked = [c for c in retrieved if c not in catalog or not can_read(catalog[c], role, partition)]
    if leaked:
        reasons.append("檢索結果含查詢者無權取得的段落，模型可能已經讀到內容：" + "、".join(leaked))
        why.append("RETRIEVAL_LEAK")
    ok = not reasons
    return {"ok": ok, "codes": why, "reasons": reasons, "cited": codes, "final": answer if ok else REFUSAL}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--role", required=True, choices=sorted(ROLE_IDS))
    ap.add_argument("--partition")
    ap.add_argument("--catalog")
    ap.add_argument("--retrieved", default="")
    ap.add_argument("--answer")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--instructions", action="store_true")
    a = ap.parse_args()
    if a.instructions:
        print(json.dumps(instructions(a.role, a.partition), ensure_ascii=False, indent=1))
        return
    try:
        cat = load_catalog(a.catalog)
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"✗ 目錄讀不進來，拒絕執行：{e}")
    if a.list:
        print("\n".join(allowed_units(cat, a.role, a.partition)))
        return
    text = Path(a.answer).read_text(encoding="utf-8") if a.answer else sys.stdin.read()
    r = gate(text, [c.strip() for c in a.retrieved.split(",") if c.strip()], a.role, cat, a.partition)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(0 if r["ok"] else 2)


if __name__ == "__main__":
    main()
