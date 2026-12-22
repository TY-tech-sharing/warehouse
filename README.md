# 倉儲新聞雷達

每日整理倉儲自動化設備、AI 與 agentic AI 應用,並附上整理者的理解與判斷。舊期數會保留。

## 檔案結構

```
index.html              網頁(讀取 data/ 下的資料)
data/index.json         所有期數的清單,新的一期要加在這裡
data/YYYY-MM-DD.json    每天一個檔案
scripts/check_news.py   資料檢查腳本
.github/workflows/      推送時自動執行檢查
```

## 每天新增一期

1. 新增 `data/2026-12-21.json`(格式見下)。
2. 在 `data/index.json` 的 `editions` 加一筆,`count` 是這期的新聞總數,`must_read` 是必看的數量:
   ```json
   { "date": "2026-12-21", "issue": 2, "file": "data/2026-12-21.json", "count": 12, "must_read": 3 }
   ```
3. 在本機執行 `python scripts/check_news.py` 確認沒有錯誤,再提交。推送後 GitHub Actions 也會自動檢查一次,並檢查連結是否有效。

## 每期檔案格式

```json
{
  "schema_version": 1,
  "edition": { "date": "2026-12-21", "issue": 2, "generated_at": "2026-12-21T09:00:00+08:00" },
  "items": [
    {
      "id": "iso21423",
      "cat": "auto",
      "kind": "標準",
      "must_read": true,
      "date": "2026-11-02",
      "date_precision": "day",
      "title": "…",
      "summary": "…",
      "analysis": { "by": "claude", "understand": "…", "why": "…" },
      "sources": [{ "name": "A3 Automate", "url": "https://…" }],
      "tags": ["AMR", "標準"]
    }
  ]
}
```

| 欄位 | 說明 |
| --- | --- |
| `id` | 固定不變。同一篇文章出現在不同期,要用同一個 id,收藏才不會錯位。只能用小寫英文、數字、連字號 |
| `cat` | 雷達的扇區,只能是 `auto`(自動化)、`ai`(AI 與 Agentic)、`mkt`(市場與台灣) |
| `kind` | 卡片上顯示的細分標籤,例如「標準」、「人形機器人」,可自由填寫 |
| `must_read` | `true` 會排在最上方的必看區,建議每期不超過 5 則 |
| `date` / `date_precision` | `day` 填 `YYYY-MM-DD`,`month` 填 `YYYY-MM`,`unknown` 填 `null`。分組與雷達距離由網頁依期數日期自動計算 |
| `analysis` | 整理者(Claude)的判斷,`by` 固定填 `claude`,與原文摘要分開顯示 |
| `date_label` | 選填。想自己指定日期顯示文字時才填,例如「約 2025 年(日期未標示)」 |
| `sources[].link_unverifiable` | 選填。網站會擋機器人(GitHub 上檢查會回 404 或 403),但你用瀏覽器確認過連結有效時填 `true`,檢查就只提醒、不算錯誤 |
| `sources[].list_page` | 只有找不到單篇文章網址、只能放列表頁時才填 `true`,並在 `name` 註明 |
| `tags` | 至少一個。收藏頁會統計常收藏的主題,之後也用來找相近的文章 |

## 收藏

收藏存在各人瀏覽器的 localStorage,不會上傳,換裝置或清除瀏覽器資料就會消失。
