# n8n-file-store

Public file storage for n8n upload/download workflow。

呢個 repo 係 n8n 上載流程嘅公開面：一個經 GitHub Pages 發布嘅上載頁，
將檔案 POST 去 n8n webhook，再攞返公開下載連結。n8n workflow 本體唔喺呢個 repo。

## 架構

```text
瀏覽器
  │  開啟 upload.html（GitHub Pages，公開）
  │  https://hkteddychan.github.io/n8n-file-store/upload.html
  ▼
upload.html（純靜態頁，無 build、無框架）
  │  POST multipart/form-data，欄位名 data
  │  https://n8n.tedton.hk/webhook/hermes-file-upload
  ▼
n8n workflow（唔喺呢個 repo，行為未喺 repo 內可審）
  │  回傳 JSON，頁面讀取 download_url 顯示下載連結
  ▼
公開下載連結（到期／刪除政策未驗證，見下面「未驗證」）
```

Repo 內容：

| 檔案 | 用途 |
|---|---|
| `upload.html` | 上載頁（HTML/CSS/JS 單檔，繁中 UI） |
| `test_upload.txt` | 2026-11-03 上載測試留低嘅檔案 |
| `scripts/ci_check.py` | CI 檢查：secret scan、HTML 檢查、workflow SHA pinning（stdlib only） |
| `.github/workflows/ci.yml` | CI workflow（push main／PR 觸發，唯讀權限） |
| `.github/pull_request_template.md` | PR 模板（根源／修法／測試／風險／rollback／未驗證） |

## 🔴 風險（必讀）

**上載面目前公開而且無 auth。** Repo 公開、Pages 頁公開、webhook URL 寫死喺公開 JS，
無 token、無登入、無簽名。任何人知道條 URL 都可以上載任意類型檔案並取得公開連結。
已知風險：

1. **濫用託管**：惡意軟件／釣魚內容可以掛喺呢個帳戶同 tedton.hk 域名之下，
   有 GitHub ToS 同域名信譽風險。
2. **儲存同頻寬耗盡**：頁面宣稱最大 2GB，但客戶端無大小／類型驗證（2GB 只係文字）；
   server 端有冇驗證未驗證。
3. **上載物可能入公開 git 歷史**（由 `test_upload.txt` 嘅 commit 推斷，待 workflow 驗證）：
   一旦入歷史，之後刪檔都刪唔走，要 rewrite history 先清得走。
   另外 GitHub 單檔上限 100MB，同 2GB 宣稱唔相容，證明現設計上限唔可信。
4. **下載連結公開**：攞到連結嘅人就可以下載；有冇到期、點刪除，未驗證。
   **唔好上載任何敏感、個人或侵權內容。**

以下決定等 Szeto 本人拍板，唔好自行執行：停用 Pages、webhook 加 auth、
上載頁搬去 Cloudflare Access 後面、儲存搬去 R2、刪除已上載檔案、repo 轉 private。
喺拍板之前，呢個 README 只記錄現況，唔代表現況安全。

## 開發

無 build step。改 `upload.html` 後，本地跑同 CI 完全相同嘅檢查：

```bash
python3 scripts/ci_check.py              # tracked 檔案 + git 歷史 secret scan、HTML 檢查
python3 scripts/ci_check.py --no-history # 只查工作樹（快啲）
```

CI 喺 push `main` 同每個 PR 觸發，action 以完整 commit SHA pin 住，
workflow 權限唯讀（`contents: read`）。檢查包括：常見 secret 格式、
tracked 檔案大小上限 10MB（上載物唔應該入 git）、HTML 基本結構
（doctype／lang／charset／viewport／title／標籤配對／id 唯一／
`getElementById` 對得返／`target=_blank` 要 `rel=noopener`／唔准 `http://` 同 `javascript:` 連結）。

注意：secret scan 只係防呆，唔係保證。真 secret 入咗 repo 就要當已洩漏，
即刻輪換，唔好只係刪檔。

## 未驗證

以下全部要查 n8n 本體先定到，repo 內無資料，唔好估：

- Webhook server 端有冇驗證、限速、檔案大小／類型限制
- 上載檔案實際落點（係咪真係 commit 入呢個 repo）同 n8n 嘅 GitHub credential scope
- 公開下載連結嘅到期同刪除政策
- 2GB 上限真偽
