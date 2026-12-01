# 模擬盤公開看板

## 本地預覽

在本目錄執行以下指令，再用瀏覽器開啟 `http://127.0.0.1:8000/`。

```sh
python3 build_data.py
python3 -m http.server 8000 --bind 127.0.0.1
```

已附上本次用來源檔產出的 `data/dashboard.json`，可直接用靜態伺服器預覽。載入 HTML、CSS、JavaScript 和 JSON 後，切換分頁與排序都在瀏覽器內完成。介面使用繁體中文，所有時間為 Asia/Taipei。資料組裝只需 Python 3.9 以上的標準庫和系統的 Asia/Taipei 時區資料。

## 資料來源

| 系統 | 預設根目錄 | 環境變數 |
| --- | --- | --- |
| 台股模擬部門 | `/workspace/tw-paper-dept` | `TW_PAPER_ROOT` |
| 動能壓縮破壞 S2.0 | `/workspace/crypto-dept/forward-test` | `S2_PAPER_ROOT` |
| 高頻組合 v2 | `/workspace/crypto-dept/forward-test-v2` | `V2_PAPER_ROOT` |

- 台股讀取 `snapshots/` 的最新結算（含同日修訂）、`ledger/events.jsonl`、正式決策、最新 cycle 所指的 PRELIM、最新風控審查、結構性排除報告。最新 SCORECARD 僅解碼規格允許的頂層欄位，淨值與加權指數都採用其中的 `nav_vs_taiex`。
- 加密盤讀取 `frozen_config.json` 及 `state/` 下的 `state.json`、`equity.csv`、`ledger.csv`、`events.jsonl`、`scan_runs.jsonl`。今日盈虧以最後一根 K 的台北日期為準，減去前一個有紀錄日期的日末權益。回撤取來源欄位。S2.0 的交易帳目前為空，日後有資料時可包含訊號時間、進場價、停損、目標、部位比例、出場、gross／手續費／資金費／netR、權益影響和未平倉估值。持倉表只取實際欄位，成交紀錄仍以事件檔為準。
- 建議在台股結算及兩個加密盤掃描各自完成後執行一次 `python3 build_data.py`。腳本唯讀來源，原子替換腳本所在目錄的 `data/dashboard.json`。

## 取捨與資料疑義

- 「今日」採各系統最新結算日或最後一根 K 的台北日期，並列出日期。資料缺漏使用 `null`，畫面顯示「資料缺」，曲線保留斷點。
- v2 採用開倉事件的風險比例顯示部位數量。現價、美元未實現盈虧、停利由於現有來源缺欄而顯示「資料缺」。規格選配的 4 小時參考價未接入。
- 成交表列出 OPEN 並標為「開倉」。只有 CLOSE 能顯示已實現盈虧，來源只有 netR 時標示 R。部分平倉或平倉若缺交易時間或價格，對應欄位顯示「資料缺」。
- 現有台股來源沒有實際持倉或 FILL 樣本，對未來事件僅對應可辨識的欄位。決策與風控公開文字中的識別資訊會以占位文字遮蔽。
