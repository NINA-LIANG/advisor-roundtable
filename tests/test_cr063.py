"""CR-063：撤回的審閱紀錄保留在 withdrawn，不計入審閱"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def test_withdrawn_review_kept_and_not_counted():
    import build_site
    d = json.loads((ROOT / "knowledge/exam/review.zh.json").read_text(encoding="utf-8"))
    w = d.get("withdrawn", [])
    assert any(x.get("withdrawn", {}).get("cr") == "CR-063" and x["withdrawn"].get("reason") for x in w)
    st = build_site.exam_review_state()
    assert not any(r.get("blueprint_sha") == st["sha"] and r in w for r in d.get("reviews", []))
    assert st["reviewed"] == any(r.get("blueprint_sha") == st["sha"] and r.get("date") for r in d.get("reviews", []))
