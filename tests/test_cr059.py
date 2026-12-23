"""CR-059 多層驗證：代號與目錄、股價資料完整性與異常值、哪些檢查有問題就停、哪些沿用舊資料"""
import datetime as dt
import json
import re
import shutil
from pathlib import Path

import pytest

import build_catalog
import contracts
from validate_data import check_tw, tw_outliers, validate

ROOT = Path(__file__).resolve().parent.parent
GOV = ROOT / "knowledge" / "governance"
DAILY = (ROOT / ".github" / "workflows" / "daily-update.yml").read_text(encoding="utf-8")
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


# ---------- (a) 代號流水號與目錄 ----------
def test_catalog_serials_are_consistent():
    cat = json.loads((GOV / "catalog.json").read_text(encoding="utf-8"))
    assert contracts.check_catalog(cat) == []


def test_catalog_problems_are_found():
    cat = json.loads((GOV / "catalog.json").read_text(encoding="utf-8"))
    gap = dict(cat, units=[u for u in cat["units"] if u["code"] != "INS-LAW-03"], count=cat["count"] - 1)
    assert any("INS-LAW-03" in e for e in contracts.check_catalog(gap))
    assert contracts.check_catalog(gap, retired=["INS-LAW-03"]) == []
    dup = dict(cat, units=cat["units"] + [cat["units"][0]], count=cat["count"] + 1)
    assert any("重複" in e for e in contracts.check_catalog(dup))
    assert any("count" in e for e in contracts.check_catalog(dict(cat, count=1)))


def test_retired_code_cannot_come_back():
    cat = json.loads((GOV / "catalog.json").read_text(encoding="utf-8"))
    assert any("停用" in e for e in contracts.check_catalog(cat, retired=["INS-LAW-01"]))


def test_removed_code_must_be_retired():
    old, new = {"units": [{"code": "BKS-TEC-03"}, {"code": "BKS-TEC-02"}]}, {"units": [{"code": "BKS-TEC-02"}]}
    assert contracts.removed_codes(old, new, retired=[]) and contracts.removed_codes(old, new, retired=["BKS-TEC-03"]) == []


def test_every_code_in_knowledge_files_is_in_catalog():
    codes = {u["code"] for u in build_catalog.catalog()["units"]}
    for p in (ROOT / "knowledge").glob("*.zh.json"):
        for c in re.findall(r'"code": ?"([A-Z]{3}-[A-Z0-9]{2,3}-[A-Z0-9]{1,3})"', p.read_text(encoding="utf-8")):
            assert c in codes, f"{p.name} {c}"


# ---------- (d) tw.json ----------
@pytest.fixture
def tw():
    return json.loads((ROOT / "data" / "tw.json").read_text(encoding="utf-8"))


def test_current_tw_has_no_errors(tw):
    assert check_tw(tw)[1] == []


@pytest.mark.parametrize("field", ["c", "n", "p", "chg", "tv", "ma", "m", "i", "pe", "dy", "pb"])
def test_missing_stock_field_blocks(tw, field):
    del tw["stocks"][5][field]
    assert check_tw(tw)[1]


@pytest.mark.parametrize("field", ["t", "cd", "dy"])
def test_missing_etf_field_blocks(tw, field):
    del tw["etfs"][3][field]
    assert any(field in e for e in check_tw(tw)[1])


@pytest.mark.parametrize("field,bad", [("pe", -3), ("pe", "12"), ("dy", -1), ("pb", 0), ("tv", -5), ("ma", 0), ("chg", None), ("p", True), ("p", float("nan"))])
def test_impossible_value_blocks(tw, field, bad):
    tw["stocks"][0][field] = bad
    assert check_tw(tw)[1]


@pytest.mark.parametrize("change", [lambda d: d.pop("ind_pe"), lambda d: d.update(mkt_pe=None), lambda d: d.update(mkt_pe=900),
                                    lambda d: d["ind_pe"]["24"].update(med=-1), lambda d: d["ind_pe"].pop("24")])
def test_missing_peer_median_blocks(tw, change):
    """少了同業中位數，網頁會默默改用「只有熱門股」的中位數，價值派分數就變了"""
    change(tw)
    assert any("中位數" in e for e in check_tw(tw)[1])


def test_duplicate_and_wrong_date_block(tw):
    tw["stocks"].append(dict(tw["stocks"][0]))
    assert any("重複" in e for e in check_tw(tw)[1])
    tw["stocks"].pop()
    tw["asof"] = "2026-01-02"
    assert any("dates" in e for e in check_tw(tw)[1])


def test_single_outlier_warns_but_many_block(tw):
    tw["stocks"][0]["chg"] = 35.0
    assert check_tw(tw)[1] == [] and any(tw["stocks"][0]["c"] in w for w in tw_outliers(tw))
    for s in tw["stocks"][:40]:
        s["chg"] = 35.0
    assert any("異常" in e for e in check_tw(tw)[1])


def test_unadjusted_split_is_reported(tw):
    """1235 → 50.8：每天跌停一個月也到不了，一定是面額變更或分割沒有還原"""
    s = tw["stocks"][0]
    s["m"] = [354.5, 443, 660, 545, 860, 669, 886, 1010, 1235, 50.8, 37.7, 36.95]
    s["p"] = 39.05
    assert any(s["c"] in w and "還原" in w for w in tw_outliers(tw))
    s["m"] = [100, 200, 380, 400, 300, 160, 200, 210, 190, 205, 220, 230]   # 一個月翻倍雖然少見，但漲停連續就做得到
    s["p"] = 240
    assert not any(s["c"] in w and "還原" in w for w in tw_outliers(tw))


def test_outliers_show_up_as_warning_not_error(tmp_path):
    for d in ("data", "knowledge"):
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("raw", "status.json", "chunks"))
    p = tmp_path / "data" / "tw.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["stocks"][0]["chg"] = 35.0
    p.write_text(json.dumps(d), encoding="utf-8")
    errors, warnings, status = validate(tmp_path, today=dt.date.fromisoformat(d["asof"]))
    assert errors == [] and any(d["stocks"][0]["c"] in w for w in warnings) and status["datasets"][0]["state"] == "warn"


# ---------- Fail-Closed／Fail-Open ----------
def steps(yml):
    """workflow 的步驟：{名稱: 區塊文字}（不裝 PyYAML，照縮排切）"""
    body = yml[yml.index("  update:") if "  update:" in yml else yml.index("    steps:"):]
    return {b.split("\n", 1)[0].split("#")[0].strip().removeprefix("name: "): b for b in re.split(r"\n      - ", body)[1:]}


def test_fetchers_fail_open_and_open_issue():
    st = steps(DAILY)
    fetch = {k: b for k, b in st.items() if "scripts/fetch_" in b}
    assert len(fetch) >= 8
    for k, b in fetch.items():
        assert "continue-on-error: true" in b, f"{k} 逾時應該沿用舊資料"
    assert "if: always()" in st["通知"] and "gh issue create" in st["通知"]


def test_gates_fail_closed_and_run_before_publish():
    st = steps(DAILY)
    names = list(st)
    pub = names.index("保存資料快照")
    for k in ("資料品質檢查（沒過就不發佈）", "發佈前契約檢查（沒過就不發佈）", "重建網站"):
        assert "continue-on-error" not in st[k], k
        assert names.index(k) < pub, k
    assert "scripts/contracts.py" in CI and "--base" in CI


def test_gate_list_matches_reality():
    """contracts.json 的檢查清單不能只是紙上規定：每一項都要指到真的存在的測試"""
    c = json.loads((GOV / "contracts.json").read_text(encoding="utf-8"))
    tests = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py"))
    modes = {g["mode"] for g in c["gates"]}
    assert modes == {"fail_closed", "fail_open"}
    rules = [r for s in c["instructions"].values() for r in s["refuse"] + s["degrade"]]
    for x in c["gates"] + rules:
        assert f"def {x['test']}(" in tests, x
    for s in ("build_site", "kb_gate", "export_corpus"):
        i = c["instructions"][s]
        assert i["system"] and i["developer"] and i["refuse"] and i["degrade"], s


def test_core_guard_covers_frozen_assets_and_contracts():
    import core_guard
    files = {c[1] for c in core_guard.CORE}
    for f in ("knowledge/sources.json", "knowledge/governance/contracts.json", "scripts/contracts.py", "knowledge/experiment/*.json"):
        assert f in files, f


def test_all_contracts_pass_on_repo():
    assert contracts.check_all(ROOT) == []
