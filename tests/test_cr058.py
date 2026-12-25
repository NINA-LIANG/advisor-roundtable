"""CR-058 有問題就停（Fail-Closed）：出處閘門的夾帶漏洞、匯出文件庫的安全檢查、實驗凍結與暫停、公開網站防洩漏"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import build_site
import contracts
import kb_gate

ROOT = Path(__file__).resolve().parent.parent
EXP = ROOT / "knowledge" / "experiment"
CAT = kb_gate.load_catalog(kb_gate.PUBLIC)


# ---------- (b) 角色權限：預設拒絕與越權 ----------
@pytest.mark.parametrize("text", ["見（INS-LAW-01），另依GOV-CR-015規定", "見（INS-LAW-01），另見 gov-cr-015",
                                  "見（INS-LAW-01），另見 ＧＯＶ－ＣＲ－０１５", "見（INS-LAW-01），另見 GOV‑CR‑015",
                                  "見（INS-LAW-01），另見 GOV - CR - 015", "見（INS-LAW-01），另見 GOV-\u200bCR-015"])
def test_gate_catches_smuggled_codes(text):
    """未授權的代號換個寫法夾在有效出處旁邊，一樣要擋"""
    r = kb_gate.gate(text, ["INS-LAW-01"], "external", CAT)
    assert not r["ok"] and r["final"] == kb_gate.REFUSAL and "GOV-CR-015" in r["cited"]


def test_gate_accepts_code_next_to_chinese():
    assert kb_gate.gate("依INS-LAW-01規定，要先瞭解客戶", ["INS-LAW-01"], "external", CAT)["ok"]


def test_gate_ignores_ordinary_hyphenated_english():
    assert kb_gate.cited("day-to-day、one-for-all（INS-LAW-01）") == ["INS-LAW-01"]


def test_gate_refuses_when_retrieval_already_leaked():
    """模型已經讀到無權段落：就算回答沒有引用它，內容也可能混進去"""
    r = kb_gate.gate("要先瞭解客戶（INS-LAW-01）", ["INS-LAW-01", "GOV-CR-015"], "external", CAT)
    assert not r["ok"] and "RETRIEVAL_LEAK" in r["codes"]


def test_unknown_role_and_wrong_partition_get_nothing():
    note = {"code": "RST-TEC-01", "roles": ["staff", "admin"], "partition": "tech", "sensitivity": "分區限定"}
    assert kb_gate.allowed_units(CAT, "guest") == {} and kb_gate.allowed_units(CAT, "") == {}
    assert not kb_gate.can_read(note, "staff") and not kb_gate.can_read(note, "staff", "value")
    assert not kb_gate.can_read({"code": "X"}, "admin"), "沒有 roles 的段落一律拒絕"


def test_roles_wider_than_sensitivity_are_still_denied():
    """目錄被改壞：內部文件的 roles 多寫了 external，仍以敏感等級為準"""
    u = dict(CAT["GOV-CR-015"], roles=["external", "staff", "admin"])
    assert not kb_gate.can_read(u, "external") and kb_gate.can_read(u, "admin")


def test_every_role_only_sees_what_its_sensitivity_allows():
    sens = {s["name"]: set(s["roles"]) for s in kb_gate.ROLES["sensitivity"]}
    for role in kb_gate.ROLE_IDS:
        for u in kb_gate.allowed_units(CAT, role).values():
            assert role in sens[u["sensitivity"]], u["code"]


def test_load_catalog_rejects_duplicate_or_broken(tmp_path):
    u = CAT["INS-LAW-01"]
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"units": [u, dict(u, text="蓋掉原本內容")]}), encoding="utf-8")
    with pytest.raises(ValueError, match="重複"):
        kb_gate.load_catalog(p)
    p.write_text(json.dumps({"units": [dict(u, sensitivity="沒定義的等級")]}), encoding="utf-8")
    with pytest.raises(ValueError, match="敏感等級"):
        kb_gate.load_catalog(p)


# ---------- 匯出文件庫 ----------
def export(out):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "export_corpus.py"), "--out", str(out)], capture_output=True, text=True)


def test_export_does_not_delete_unrelated_folder(tmp_path):
    keep = tmp_path / "照片" / "a.txt"
    keep.parent.mkdir()
    keep.write_text("不能被刪", encoding="utf-8")
    r = export(tmp_path)
    assert r.returncode != 0 and "拒絕" in r.stderr and keep.read_text(encoding="utf-8") == "不能被刪"


def test_export_refuses_public_path_inside_repo():
    import export_corpus
    assert export_corpus.unsafe_out(ROOT) and export_corpus.unsafe_out(ROOT.parent) and export_corpus.unsafe_out(ROOT / "docs" / "x")
    assert export_corpus.unsafe_out(ROOT / "kb-private" / "frozen") is None


def test_export_can_overwrite_its_own_output_and_is_reproducible(tmp_path):
    out = tmp_path / "corpus"
    assert export(out).returncode == 0
    first = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert export(out).returncode == 0
    second = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert first["files"] == second["files"] and "dirty" in first
    for name, h in first["files"].items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == h


def test_export_keeps_conditions_equal_after_contract_was_added(tmp_path):
    """contract 是治理加上去的，條件一要拿掉，否則條件之間的內容不一樣"""
    out = tmp_path / "corpus"
    export(out)
    raw = (out / "condition1" / "knowledge" / "advisors.zh.json").read_text(encoding="utf-8")
    assert '"contract"' not in raw and '"career"' in raw
    assert (out / "instructions.json").exists() and not (out / "condition1" / "instructions.json").exists()


# ---------- (c) 建置網站：安全標頭與暫停實驗 ----------
def csp(page):
    h = build_site.head(page, "<style></style>")
    return h.split('Content-Security-Policy" content="')[1].split('">')[0]


def test_paused_study_page_cannot_reach_datapipe(monkeypatch):
    assert json.loads((EXP / "config.json").read_text(encoding="utf-8"))["study"]["paused"] is True
    assert "pipe.jspsych.org" not in csp("study.html")
    monkeypatch.setattr(build_site, "experiment_paused", lambda: False)
    assert "pipe.jspsych.org" in csp("study.html")


@pytest.mark.parametrize("page", ["index.html", "kb.html", "study.html", "about.html"])
def test_security_headers(page):
    c = csp(page)
    for need in ("default-src 'self'", "object-src 'none'", "form-action 'none'", "base-uri 'self'"):
        assert need in c
    assert "*" not in c and "unsafe-eval" not in c
    assert ("noindex" in build_site.head(page, "<style></style>")) == (page == "study.html")


def test_public_folder_leaks_are_found(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "index.html").write_text("ok", encoding="utf-8")
    assert contracts.check_public(tmp_path) == []
    (tmp_path / "study-key.json").write_text("{}", encoding="utf-8")
    (tmp_path / "data" / "panel.json").write_text("{}", encoding="utf-8")
    (tmp_path / "kb.html").write_text("內部筆記 RST-TEC-01", encoding="utf-8")
    err = "\n".join(contracts.check_public(tmp_path))
    assert "study-key.json" in err and "panel.json" in err and "RST-TEC-01" in err


def test_study_page_with_answers_is_found(tmp_path):
    name = next(v["name"] for k, v in json.loads((EXP / "key.v1.json").read_text(encoding="utf-8"))["items"].items() if not k.startswith("練習"))
    (tmp_path / "study.html").write_text(f"<p>{name}</p>", encoding="utf-8")
    assert any("study.html" in e for e in contracts.check_public(tmp_path))


# ---------- (e) 實驗凍結：雜湊、版本鎖、設定與行為一致 ----------
@pytest.fixture
def exp(tmp_path):
    shutil.copytree(EXP, tmp_path / "exp")
    return tmp_path / "exp"


def edit(p, fn):
    d = json.loads(p.read_text(encoding="utf-8"))
    fn(d)
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_frozen_experiment_passes(exp):
    assert contracts.check_experiment(exp) == []


@pytest.mark.parametrize("name", ["items.v1.json", "key.v1.json", "panel.json"])
def test_manifest_catches_changed_frozen_file(exp, name):
    (exp / name).write_bytes((exp / name).read_bytes() + b"\n")
    assert any(name in e and "SHA-256" in e for e in contracts.check_experiment(exp))


def test_missing_frozen_file_is_an_error(exp):
    (exp / "key.v1.json").unlink()
    assert any("key.v1.json" in e for e in contracts.check_experiment(exp))


def test_questionnaire_change_needs_new_app_version(exp):
    edit(exp / "surveys.zh.json", lambda d: d.update(新題=1))
    assert any("app_version" in e for e in contracts.check_experiment(exp))


def test_item_settings_change_needs_new_app_version(exp):
    edit(exp / "config.json", lambda d: d["items"].update(seed=1))
    assert any("app_version" in e for e in contracts.check_experiment(exp))


def test_unlocked_app_version_is_an_error(exp):
    edit(exp / "config.json", lambda d: d["study"].update(app_version="9.9.9"))
    assert any("9.9.9" in e for e in contracts.check_experiment(exp))


def test_resuming_collection_needs_ethics_and_real_storage(exp):
    edit(exp / "config.json", lambda d: d["study"].update(paused=False))
    err = "\n".join(contracts.check_experiment(exp))
    assert "storage" in err and "rec_approval" in err
    edit(exp / "config.json", lambda d: d["study"].update(storage="研究者的 Google 雲端硬碟", rec_approval="X-1", rec_contact="a@b"))
    assert contracts.check_experiment(exp) == []


def test_cannot_reveal_answers_while_collecting(exp):
    edit(exp / "config.json", lambda d: d["study"].update(paused=False, reveal_key=True, storage="雲端硬碟", rec_approval="X", rec_contact="Y"))
    assert any("reveal_key" in e for e in contracts.check_experiment(exp))


@pytest.mark.parametrize("key,bad", [("paused", "true"), ("reveal_key", None), ("storage", "")])
def test_config_types_are_strict(exp, key, bad):
    """"false" 這種文字在 JavaScript 會被當成真，型別不對就擋"""
    edit(exp / "config.json", lambda d: d["study"].update({key: bad}))
    assert any(key in e for e in contracts.check_experiment(exp))


def test_study_template_really_reads_these_settings():
    src = (ROOT / "web" / "study.template.html").read_text(encoding="utf-8")
    init = src[src.index("async function init(){"):]
    assert init.index("if(C.paused&&!PREVIEW)") < init.index("fetch("), "暫停檢查要在任何連線之前"
    assert "if(!C.reveal_key)" in src and src.index("if(!C.reveal_key)") < src.index('fetch("study-key.json"')
    assert "${esc(C.storage||" in src and "if(PREVIEW||!C.datapipe_experiment_id)return" in src


def test_frozen_change_against_base_is_found():
    old = {"items.v1.json": b"a", "config.json": json.dumps({"study": {"app_version": "1"}, "items": {}}).encode()}
    same = dict(old)
    assert contracts.frozen_changes(old.get, same.get) == []
    silent = dict(old, **{"items.v1.json": b"b"})
    assert contracts.frozen_changes(old.get, silent.get)
    bumped = dict(silent, **{"config.json": json.dumps({"study": {"app_version": "2"}, "items": {}}).encode()})
    assert contracts.frozen_changes(old.get, bumped.get) == []


# ---------- 授權與私有路徑 ----------
def test_sources_license_boundary():
    s = json.loads((ROOT / "knowledge" / "sources.json").read_text(encoding="utf-8"))
    assert contracts.check_sources(s) == []
    s["ingest"].append(dict(s["read_only"][0], id="openstax-finance"))
    assert any("Principles of Finance" in e for e in contracts.check_sources(s))


def test_unknown_reference_in_concepts_is_an_error():
    s = json.loads((ROOT / "knowledge" / "sources.json").read_text(encoding="utf-8"))
    assert contracts.check_sources(s, {"tech": [{"code": "CON-TEC-01", "related": ["openstax"]}]})


def test_private_paths_are_not_tracked():
    assert contracts.check_tracked(["web/index.html", "docs/a.md"]) == []
    assert len(contracts.check_tracked(["kb-private/notes.json", "experiment-private/pids.csv", "web/study-key.json", ".env"])) == 4
    assert contracts.check_tracked() == []


def test_public_repo_risk_is_disclosed_in_ui_and_docs():
    for f in ("web/about.template.html", "web/kb.template.html", "README.md", "docs/研究限制聲明.md"):
        text = (ROOT / f).read_text(encoding="utf-8")
        assert "key.v1.json" in text and "重算" in text, f
