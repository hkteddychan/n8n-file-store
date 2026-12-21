## 根源

<!-- 問題出喺邊、點解會發生。唔好只寫症狀。 -->

## 修法

<!-- 改咗咩檔案、點改。有取捨就寫明揀咗邊個、點解。 -->

## 測試

<!-- 真跑過嘅指令同結果。CI 邏輯改動要附本地 `python3 scripts/ci_check.py` 結果；
     未跑嘅唔好寫成已驗證。 -->

- [ ] `python3 scripts/ci_check.py` 本地通過
- [ ] 無新增 secret / token / 憑證入 repo（包括測試 fixture 同 commit 歷史）

## 風險

<!-- 影響面：Pages 上載頁、n8n webhook、公開下載連結、既有檔案。
     涉及公開上載面或儲存位置嘅改動，要寫明濫用面有冇變大。 -->

## Rollback

<!-- 點還原：revert 邊個 commit / PR，仲有冇 repo 以外嘅嘢要還原。 -->

## 未驗證

<!-- 明確列出未查證嘅嘢（例如 n8n workflow 本體行為、webhook server 端驗證），唔好估。 -->

## 🔴 要 Szeto 拍板（唔好自行執行）

- [ ] 本 PR **無**包含以下任何一項；如有，已停低等 Szeto 本人確認：
  停用 GitHub Pages、webhook 加／改 auth、刪除已上載檔案、repo 轉 private、
  改 branch protection 或其他 repo 設定、對外發布。
