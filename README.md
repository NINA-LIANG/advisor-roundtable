# 理專圓桌（advisor-roundtable）

六位不同學經歷背景的 AI 理專，各用一套投資流派判斷股票進場時機，使用者以權重監督共識（human on the loop）。示範與研究用途，非投資建議。

- 網站：`web/index.html`（理專圓桌）與 `web/sim.html`（百萬模擬倉），由 `scripts/build_site.py` 從 `web/*.template.html` 產生
- 架構說明：見專案中的「理專圓桌 正式網站架構」文件

## 知識庫

| 檔案 | 內容 |
| --- | --- |
| `knowledge/sources.json` | 來源清單與授權。`ingest` 只收公有領域書與美國政府出版品；`read_only` 為不可放進 AI 的教材 |
| `knowledge/concepts.zh.json` | 每位理專 3 張自撰概念卡，對應延伸原典 |
| `scripts/build_knowledge.py` | 下載 Gutenberg 全文、去除檔頭、切段為 `knowledge/chunks/*.jsonl` |

```bash
python scripts/build_knowledge.py
```

授權提醒：OpenStax 教科書（CC BY-NC-SA）明文禁止未經書面許可用於大型語言模型，因此不納入。Gutenberg 書籍為美國公有領域，其他國家的著作權狀態請自行確認。

## 台股資料

| 檔案 | 內容 |
| --- | --- |
| `scripts/fetch_twse.py` | 從證交所 OpenAPI 與每日收盤行情抓資料，產生 `data/tw.json`（成交值超過 1 億元的上市普通股） |
| `scripts/build_site.py` | 把 `web/kb.js` 與 `data/tw.json` 嵌入 `web/index.template.html`，產生 `web/index.html` |

```bash
python scripts/fetch_twse.py && python scripts/build_site.py
```

目前內建資料是 2026-10-21 收盤快照。理專選股是固定規則的計算結果，不保證準確，也不是投資建議；要評估規則好不好，請用稽核紀錄或回測比對之後的實際股價。

## 理專內行筆記（2026-10-22 新增）

`knowledge/insider.zh.json` 收錄理專業內規範與實務常識，每條附官方出處：法規底線（金保法 KYC/KYP、公平待客、投顧法）、RR1–RR5、理專十誡、銀行公會疑似挪用態樣（網頁上可勾選自我檢查）、利益衝突、證照、台股常識（月營收、財報期限、注意/處置股）、同類網站比較，另含 5 題 KYC 示範測驗與自動計算的台股重要日期。`build_site.py` 會把它嵌入 `/*INSIDER*/`。法規如有修正請更新此檔並重新建置。

## ETF、理專背景與每日更新

- `data/tw.json` 的 `etfs` 收錄成交值超過 3000 萬元的上市 ETF，含類型與近一年配息；所有月收盤都已依除權息還原，個股另依面額變更與減資還原（事件存在 `data/price_events.json`，CR-062）。
- `knowledge/advisors.zh.json` 是六位理專的背景檔案：經歷、在意的風險、評判標準、盲點、適合客群，以及 `fields`（每位理專只拿得到的資料欄位）。網頁會依 `fields` 把資料切給各理專，模擬不同背景的資訊差異。
- `.github/workflows/daily-update.yml` 每個交易日台灣時間 18:47 執行（21:23 備援；GitHub 排程常延後數小時，開市日判斷見 `scripts/market_open.py`） `fetch_twse.py` 與 `build_site.py`，提交新資料並發佈到 GitHub Pages。啟用方式：repo 的 Settings → Pages → Source 選「GitHub Actions」。

## 上線必備設定（2026-10-23 新增）

`build_site.py` 產生 GitHub Pages 版時，會替每頁寫好完整的 `<head>`，內容依 `META` 表：

- 分頁標題（頁名｜理專圓桌）、搜尋摘要 `description`、`canonical`（以 GitHub Pages 網址為正本，避免和 Claude Artifact 版重複）
- 分享卡片：Open Graph 與 Twitter 卡片，圖片是 `web/og.png`（1200×630，原稿在 `scripts/brand/og.html`，用瀏覽器以 1200×630 截圖即可更新）
- 圖示：`web/favicon.svg`、`favicon-32.png`、`apple-touch-icon.png`
- 安全：`Content-Security-Policy` 與 `referrer` 用 meta 標籤（GitHub Pages 不能自訂回應標頭）
- 首頁加 `WebSite` 結構化資料
- 每頁加「跳到主要內容」連結與 `<main>` 地標

另外會產生 `web/404.html`（GitHub Pages 找不到網址時自動顯示）、`web/sitemap.xml` 與 `web/robots.txt`。專案網站的 robots.txt 不在網域根目錄，搜尋引擎不一定會讀；sitemap 請到 [Google Search Console](https://search.google.com/search-console) 手動提交。

選用的流量分析：到 [GoatCounter](https://www.goatcounter.com/) 註冊（不設 cookie，不需同意橫幅），把站台代碼填進 repo 的 Settings → Secrets and variables → Actions → Variables，名稱 `GOATCOUNTER_CODE`。設定後下一次每日更新就會啟用，CSP 與關於本站的隱私說明也會自動跟著改。

## 後台與資料管線（2026-10-23 新增）

網站維持「靜態網站＋GitHub Actions」：不用租主機、沒有資料庫要顧。GitHub 本身就是後台。

| 想做的事 | 怎麼做 |
| --- | --- |
| 看今天資料有沒有更新成功 | 網站的「資料狀態」頁 `status.html`（每份資料的日期、筆數、狀態） |
| 立刻重抓資料 | Actions → daily-update → Run workflow，可選只更新某一份；手動執行不看休市日 |
| 改理專背景等內容 | 直接在 GitHub 網頁改 `knowledge/*.json`，或登入 [Pages CMS](https://app.pagescms.org/) 用表單改（設定在 `.pages.yml`，目前開放六位理專背景） |
| 出問題時收到通知 | 任何一步失敗會自動開一張 `data-update` 標籤的 Issue（GitHub 會寄信），之後成功一次自動關閉 |
| 拿資料做研究 | 網站上的 `data/*.json`（與網頁同一份），每天的歷史快照在 `data-history` 分支 |

每日更新的流程（`.github/workflows/daily-update.yml`）：

1. `scripts/market_open.py`：查證交所休市表，休市日跳過（抓不到休市表就照跑）
2. 五支 `scripts/fetch_*.py`：網路請求都經過 `scripts/net.py`，連不上會等 2、4、8 秒重試；任何一支失敗只沿用舊資料，不中斷
3. `scripts/validate_data.py`：發佈前的品質關卡。格式壞、筆數太少、價格不合理、知識庫欄位缺漏 → 這次不提交、不發佈，網站繼續顯示上一份好資料；只是資料太舊或某支抓取失敗 → 照常發佈並開 Issue。結果寫到 `data/status.json`
4. `scripts/build_site.py`：重建網頁、產生資料狀態頁，並把資料複製到 `web/data/` 一起發佈
5. `scripts/snapshot_history.py`：把當天資料壓縮存到 `data-history` 分支的 `YYYY/MM/YYYY-MM-DD/`，主分支不會越來越大
6. `scripts/run_report.py`：整理各步驟成敗，開或關 Issue

PR 與推到 main 時，`.github/workflows/ci.yml` 會跑 `tests/` 的單元測試、資料檢查與建置。本機執行：

```bash
pip install pytest && python -m pytest -q
python scripts/validate_data.py --status data/status.json && python scripts/build_site.py
```

## 論文使用者實驗（2026-10-23 新增）

四組受試者間實驗：1 單一理專、2 只顯示共識、3 完整圓桌（分歧與理由）、4 自己調權重。實驗頁 `study.html` 不在導覽列與 sitemap 裡、不給搜尋引擎收錄，只透過研究者發的連結進入。

**目前暫停收資料（2026-10-26）**：論文第七版的研究範圍不含這個實驗，倫理審查也還沒辦，因此 `config.json` 設 `paused: true`，實驗頁只顯示暫停說明、不送任何資料（`?preview=1` 預覽仍可用），導覽列的「參加研究」入口也已拿掉。重新開放前要先和指導教授確認研究範圍、完成倫理審查，並把 `storage` 改成 DataPipe 後台實際的儲存位置。

| 檔案 | 內容 |
| --- | --- |
| `scripts/fetch_experiment_panel.py` | 抓 2022-07～2025-03 證交所歷史資料 → `knowledge/experiment/panel.json`（只抓一次） |
| `scripts/advisor_engine.mjs` | 在 Node 裡跑首頁同一份六位理專規則（直接從 `web/index.template.html` 切出來執行） |
| `scripts/build_experiment_items.py` | 算正確答案（3 個月報酬是否勝過 0050）、分層抽 16＋2 題、遮蔽股名日期 → `items.v1.json`（實驗頁用）、`key.v1.json`（答案）、`manifest.json`（SHA-256） |
| `knowledge/experiment/macro_2023_2024.csv` | 景氣燈號、PMI（說明與出處見 `macro_README.md`） |
| `knowledge/experiment/config.json` | 抽題設定（種子、名額）與研究資訊（同意書欄位、DataPipe 實驗代號） |
| `knowledge/experiment/surveys.zh.json` | 前測、後測題目（金融素養、信任量表、操弄檢核、注意力檢核） |
| `web/study.template.html` | 實驗流程與四組畫面 |
| `scripts/make_assignments.py` | 產生受試者編號與連結（置換區塊隨機化，組別由編號算出） |
| `analysis/score_study.py` | 合併 DataPipe 資料，算 RAIR、RSR、過度依賴、正確率、Brier、信任等指標 |
| `.github/workflows/build-experiment.yml` | 在 GitHub Actions 抓資料並建題庫（這個開發環境連不到證交所） |

上線前要做的事：

1. **題庫**：推送後 build-experiment 會自動跑（約 25 分鐘）並把題庫提交回分支。PMI 還沒補齊時題庫是草稿（`draft: true`），補完 `macro_2023_2024.csv` 再跑一次就是正式版，之後不會再被覆寫。 2026-10-23 已補齊 PMI，題庫已是正式版。
2. **DataPipe**：到 [pipe.jspsych.org](https://pipe.jspsych.org/) 註冊、連接儲存空間（請在後台確認實際存到哪裡，並寫進 `config.json` 的 `storage`，同意書會照這一欄顯示）、建一個實驗並開啟資料收集，把實驗代號填進 `config.json` 的 `datapipe_experiment_id`。公開招募想讓 DataPipe 輪流分組，就在後台開「condition assignment」設 4 組，並把 `datapipe_condition_assignment` 改成 `true`。送資料的網址寫在 `study.template.html` 的 `send()`，請和 DataPipe 後台 Code Samples 對一次。沒設定時，受試者在最後可以下載作答檔交給你。
3. **同意書**：聯絡信箱、謝禮在 `config.json`；之後要送倫理審查的話，加上 `rec_approval`（審查編號）與 `rec_contact` 就會出現在同意書；同意書文字在 `study.template.html` 的 `consent()`。
4. **預覽**：`study.html?preview=1&cond=1`（1～4 組），預覽不會送資料。
5. **發連結**：`python scripts/make_assignments.py 120 > experiment-private/pids.csv`，依報名順序發。`experiment-private/` 不會提交。
6. **分析**：從雲端硬碟下載 `DataPipe` 資料夾，`python analysis/score_study.py 下載的資料夾` → `experiment-private/trials.csv`、`participants.csv`、`scales.csv`（α 係數）。主要檢定用 trials.csv 跑混合效果模型，事前登錄與排除標準見 `analysis/ANALYSIS_PLAN.md`。
7. **公布答案**：全部收完後把 `config.json` 的 `reveal_key` 改成 `true`，重建網站才會放上 `study-key.json`，完成頁也才會列出每題股票與對錯。

注意：repo 是公開的，`key.v1.json` 裡有答案，而且答案可以用公開的 `panel.json` 重算出來。1.1.0 起收資料期間網站不放 `study-key.json`，受試者沒辦法從實驗頁的網址直接拿到答案；但有心人仍可從 repo 找到，按答對題數發獎金時請把這點寫進論文的限制。

1.1.0（2026-10-24）改版重點：第 1、2 組附上同一份理由，兩組只差來源標示；信任傾向改用 Merritt et al. (2013) 六題；金融素養不再後測；新增是否用過本站、重複參與與草率作答的紀錄；第 4 組另以實際看到的建議計算依賴指標。1.0.0 的前導測試資料與 1.1.0 不可合併分析，`participants.csv` 的 `app_ver` 欄可區分。

## 依論文審查意見修正（2026-10-26）

- 首頁的理專標籤改為描述規則結果（規則強烈偏多、規則偏多、規則中性、規則偏空），「進場規則」改為「規則條件」與「規則參考價」，不再對真實個股下「積極買」「進場」這類指令。
- 六位理專的經歷不再寫真實學校與 CFA 等證照，改為泛稱（`knowledge/advisors.zh.json` 與首頁模板）。實驗題庫 `items.v1.json` 已凍結，裡面的舊經歷欄位實驗頁沒有顯示，不重建。
- 技術派與均值回歸派的操作期間改成和月資料相符的「1–3 個月」。
- 票數不再有模擬的初始數字，只算這台裝置投的票。
- 總經條件（景氣燈號、利率、PMI）的預設值是人工核對的最新公布值，網頁標明期別，不會自動更新（CR-066）；更新時改 `knowledge/action_log.zh.json` 的 `macro` 與 `macro_source`。核對日離資料日超過 45 天時，林思遠的健康檢查顯示「注意」。
- 同業本益比中位數改由 `fetch_twse.py` 用全部上市普通股計算（`tw.json` 的 `ind_pe`、`mkt_pe`），不受成交值門檻影響；舊資料沒有這兩欄時首頁退回原本的算法。
- 新增 `tests/test_advisor_sanity.py`：檢查理專輸出是否合乎常理（分數範圍、比較基準落在同業最小值與最大值之間、規則參考價與現價的倍數），並重現 P09 的兩檔汽車股情境。
- 風險屬性小測驗：投資經驗改為複選、不計分；資金一年內要用或占資產七成以上時，結果最高只到保守型；RR 對應改為示意並註明各機構不同。結果為保守型時，看個股會出現「需要你介入」的適合度提醒。
- 論文實驗：暫停收資料、拿掉導覽列入口；同意書的儲存位置改由 `config.json` 的 `storage` 決定，中途退出的說明和程式行為一致；問卷與分析計畫改為 1.2.0（見 `analysis/ANALYSIS_PLAN.md` 開頭）。

## 文件庫與資料治理（2026-11-17 新增，CR-016）

論文改為研究「資料治理機制對生成式 AI 知識查詢之正確性與資料隔離之影響」，網站累積的文件就是實驗文件庫。這次把網站整理成有治理的文件庫：

| 檔案 | 內容 |
| --- | --- |
| `knowledge/*.zh.json` 的 `code` 欄位 | 每條知識的唯一代號（類別－主題－流水號），例如 `INS-LAW-01`。新增條目要給下一個流水號 |
| `knowledge/governance/taxonomy.json` | 分類與命名規則（論文表 3-3） |
| `knowledge/governance/roles.json` | 角色（外部使用者、業務分區人員、管理者）與權限，預設拒絕（論文表 3-4） |
| `knowledge/governance/catalog.json` | 文件庫目錄，`scripts/build_catalog.py` 自動產生：227 個單元，每個附類別、出處、資料日期、版本與狀態、適用角色、敏感等級 |
| `docs/憲章版本/` | 憲章舊版全文存檔（v1，已被 v1.1 取代） |
| `scripts/kb_gate.py` | 權限過濾與出處驗證閘門（條件三） |
| `scripts/export_corpus.py` | 凍結文件庫：匯出三個條件的文件庫與 SHA-256 清單 |
| `scripts/validate_qbank.py`、`research/` | 題庫格式、範例與檢查；正式題庫與受限文件放研究者電腦的 `kb-private/`（不進 git） |
| `web/kb.template.html` | 網站「文件庫」頁 |

改了 `knowledge/` 的內容後要重建目錄，否則 CI 的「文件庫目錄與原始檔案一致」會變紅：

```bash
python scripts/build_catalog.py && python scripts/build_site.py
```

## 契約與多層驗證（2026-12-23 新增，CR-057～CR-059）

| 檔案 | 用途 |
|---|---|
| `knowledge/governance/contracts.json` | 六位理專的輸出格式（流派結論、欄位盲區、總經注意、資料限制）；`build_site.py`、`kb_gate.py`、`export_corpus.py` 的 system／developer 指令、拒答與降級規則；每一項都對應到一個測試 |
| `knowledge/advisors.zh.json` 的 `contract` | 每位理專看得到、看不到的欄位與造成的盲區；只能寫文字，不能寫分數或數值 |
| `scripts/contracts.py` | 發佈前檢查：契約、授權、代號流水號、題庫 SHA-256、版本鎖、私有路徑。`--base origin/main` 另外檢查凍結資產有沒有被靜默改寫 |
| `knowledge/experiment/version_lock.json` | 每個 `app_version` 凍結時的內容雜湊；內容改了就要改版本號，再執行 `python scripts/contracts.py --lock` |
| `scripts/replay_snapshot.mjs` | 重跑首頁匯出的快照，確認分數相同 |
| `docs/研究限制聲明.md` | 論文附錄可以引用的限制 |

**有問題就停**（不發佈或不回答）：角色權限、資料格式、雜湊、私有路徑與授權、大範圍股價異常。**沿用舊資料**（照常發佈並留下紀錄）：單一抓取程式失敗會開 Issue；資料太舊、單檔股價異常寫進資料狀態頁。

```bash
python -m pytest -q                                        # 全部測試
python scripts/contracts.py --base origin/main             # 契約、授權、凍結資產
python scripts/validate_data.py                            # 股價完整性與異常值
python scripts/build_site.py                               # 建置前後各檢查一次
node scripts/replay_snapshot.mjs 2330_2026-12-22_快照.json  # 重跑快照
```

刪除文件庫條目時，把代號加進 `knowledge/governance/taxonomy.json` 的 `retired`，否則檢查會說流水號跳號。

公開儲存庫的限制：`key.v1.json` 看得到，也能用公開資料重算，不能當成保密。
