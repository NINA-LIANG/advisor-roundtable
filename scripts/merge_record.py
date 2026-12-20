"""CR-043：檢查 PR 說明的「合併紀錄」需求者欄位都有填（論文 3.6.3：未填寫合併紀錄者不予合併）。

範本在 .github/pull_request_template.md。HTML 註解（<!-- -->）是填寫提示，不算有填；寫「無」算有填。
用法（CI 的 pull_request 事件）：PR_BODY="..." python scripts/merge_record.py
個人 repo 無法把檢查設成「必須通過才能合併」，所以這一步紅了只是提醒，不會擋下合併按鈕；觀察期內需求者自律不合併紅燈 PR。
"""
import os
import re
import sys

REQUESTER = ["實際檢查內容", "比對依據", "看了哪些自動檢查", "無法自行確認、相信 AI 說明的部分",
             "是否閱讀程式或請 AI 解說程式", "與流程的偏離", "決定與理由"]
AUTHOR = ["對應需求與變更單", "AI 工具與模型版本", "合併前後測試數量", "先紅後綠證據"]


def fields(body):
    """{欄位: 內容}；去掉 HTML 註解"""
    text = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    out = {}
    for line in text.splitlines():
        m = re.match(r"\s*[-*]\s*([^：:]+)[：:](.*)$", line)
        if m:
            out[m.group(1).strip()] = m.group(2).strip()
    return out


def missing(body):
    """回傳 (缺的需求者欄位, 缺的提出者欄位)"""
    f = fields(body)
    return [k for k in REQUESTER if not f.get(k)], [k for k in AUTHOR if not f.get(k)]


def main():
    body = os.environ.get("PR_BODY", "")
    if "合併紀錄" not in body:
        print("::error::PR 說明沒有「合併紀錄」。請照 .github/pull_request_template.md 補上（CR-043）。")
        sys.exit(1)
    req, auth = missing(body)
    for k in auth:
        print(f"::warning::合併紀錄的「{k}」還沒填（AI 或提出者填）。")
    if req:
        print(f"::error::合併紀錄的需求者欄位還沒填：{'、'.join(req)}。需求者合併前請在 PR 說明填好（每欄寫「無」也算），存檔後這項檢查會重跑（CR-043）。")
        sys.exit(1)
    print("ok  合併紀錄已填寫")


if __name__ == "__main__":
    main()
