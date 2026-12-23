"""CR-060 決策工作台（web/workbench.html）：引擎驗收案例、安全設定、和知識庫一致。"""
import json
import re
import subprocess
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "web" / "workbench.html").read_text(encoding="utf-8")


def script(sid):
    return re.search(rf'<script[^>]*id="{sid}"[^>]*>(.*?)</script>', HTML, re.S).group(1)


@lru_cache
def result():
    p = subprocess.run(["node", str(ROOT / "tests" / "workbench_run.mjs")], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def test_builtin_cases_all_pass():
    cases = result()["cases"]
    assert len(cases) >= 14
    assert [c for c in cases if not c["ok"]] == []


def test_random_inputs_never_leak_broken_numbers():
    r = result()["random"]
    assert r["done"] >= 100
    assert r["bad"] == []


def test_crisis_card_same_as_knowledge_base():
    kb = json.loads((ROOT / "knowledge" / "crisis.zh.json").read_text(encoding="utf-8"))
    assert json.loads(script("crisis-data")) == {k: kb[k] for k in ("cards", "contacts")}


def test_no_html_injection_or_eval():
    code = script("engine") + script("ui")
    for w in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert w not in code, w


def test_csp_only_allows_claude_api():
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"', HTML).group(1)
    assert "default-src 'none'" in csp
    assert "connect-src https://api.anthropic.com;" in csp
    assert "require-trusted-types-for 'script'" in csp


def test_key_is_never_stored():
    ui = script("ui")
    assert "localStorage.setItem" not in ui and "sessionStorage" not in ui
    assert not re.search(r"sk-ant-[A-Za-z0-9]{8}", HTML)


def test_regs_link_to_official_text_with_year():
    for r in result()["regs"]:
        assert r["url"].startswith("https://law.moj.gov.tw/"), r
        assert r["year"], r


def test_disclaimer_and_not_listed_yet():
    assert "非投資建議" in result()["disclaimer"] and "非投資建議" in HTML
    assert '<meta name="robots" content="noindex">' in HTML
    assert "workbench" not in (ROOT / "web" / "sitemap.xml").read_text(encoding="utf-8")


def test_banned_words_and_kyc_match_site_rules():
    charter = (ROOT / "web" / "charter.template.html").read_text(encoding="utf-8")
    words = re.findall("「([^」]+)」", re.search(r"<b>不保證</b>：不說((?:「[^」]+」)+)", charter).group(1))
    listed = re.search(r"const BANNED = \[([^\]]+)\]", script("engine")).group(1)
    assert words and all(f'"{w}"' in listed for w in words)
    quiz = (ROOT / "knowledge" / "insider.zh.json").read_text(encoding="utf-8")
    assert all(k in quiz for k in result()["kyc"])
