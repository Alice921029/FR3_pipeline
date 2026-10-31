# 首頁入口與內部程式

## 一般使用者的主要入口

| 首頁內容 | 用途 |
|---|---|
| README.md | 專案說明及操作入口 |
| Run_Pipeline.cmd | 雙擊進入操作視窗；尚未設定時先引導首次設定 |
| Setup_Pipeline.cmd | 雙擊開啟整合環境設定，可重新選擇或安裝環境 |
| Run_Pipeline.sh | Linux：開啟同一個操作視窗，或以 --config／--input-dir 執行 |
| Setup_Pipeline.sh | Linux：前置檢查與整合安裝，見 [LINUX.md](LINUX.md) |
| docs/ | 新手指南、輸入規格、安裝維護與驗證紀錄 |
| examples/ | 可直接載入的模擬 RGB-D 範例 |
| internal/ | 所有內部程式與維護工具，日常不用逐一執行 |

GitHub 預設分支為 main。若看不到兩個 .cmd 入口，先確認分支並重新整理；下載 ZIP 的使用者需重新下載最新版，舊 ZIP 不會自動更新。可直接核對 [Run_Pipeline.cmd](https://github.com/Alice921029/FR3_pipeline/blob/main/Run_Pipeline.cmd) 及 [Setup_Pipeline.cmd](https://github.com/Alice921029/FR3_pipeline/blob/main/Setup_Pipeline.cmd)。

## Run_Pipeline.cmd 與 run_pipeline.py

Linux 的 Run_Pipeline.sh 經 internal/linux/entry.py 呼叫同一個 app.py／run_pipeline.py；internal/linux/install.py 管理 Linux 安裝。internal/fr3/runtime.py 共用環境隔離與開啟檔案功能。Windows 安裝工具仍在 internal/windows。兩個系統沒有各自複製一套推論流程。

Run_Pipeline.cmd 是 Windows 命令指令碼，負責找對啟動器、讀取本機環境並開啟操作視窗。它適合一般使用者雙擊，也會把進階命令列參數轉交給啟動器。

internal/run_pipeline.py 是 Python 的流程主程式，由操作視窗呼叫。它依序安排 Trellis、尺度校正、模板、SAM6D 及結果檢查，需要 Python 環境與工作設定，不是一般使用者應雙擊的入口。兩者是前後相接的不同層級，並非兩套互相替代的操作方式。

```text
Run_Pipeline.cmd
  → internal/windows/Launch.ps1
  → internal/app.py（操作視窗）
  → internal/run_pipeline.py（整套流程）
  → internal/fr3/（各步驟）
```

## internal/ 放什麼？

| 內容 | 用途 |
|---|---|
| app.py | 建模照片／場景選檔、相機參數、預設自動目標模式、手動進階控制、執行及報告 |
| run_pipeline.py | 串接整套流程的主程式 |
| fr3/ | 資料驗證、工作設定、Trellis/SAM6D worker、尺度、模板、結果與報告 |
| windows/ | Launch、Configure、整合安裝、SAM6D/Trellis 個別安裝與共用 PowerShell 工具 |
| scripts/ | 原始碼/權重下載、GPU 檢查及舊實驗資料匯入等維護工具 |
| environment/ | 兩個模型的套件版本、SAM6D 修正 patch、權重來源與雜湊 |
| config/ | settings.example.json、job.example.json，供維護人員參考格式 |
| tests/ | CPU 資料/尺度/操作流程測試，以及 Windows 啟動與設定保留測試 |
| requirements.txt | 基礎工具套件，不是完整 GPU 模型環境 |

原本根目錄的 Setup_SAM6D.ps1、Setup_Trellis.ps1 現在都在 internal/windows/。一般使用者從 Setup_Pipeline.cmd 進入，由整合安裝呼叫它們。

## GitHub 設定與本機資料

.github/、.gitignore、.gitattributes 保留在根目錄，供 GitHub Actions、忽略大型檔案及文字格式設定使用。

本機的 settings.local.json、*.local.json、data/、runs/、cache/ 位置保持不變，但不提交到 GitHub。本次整理不移動既有影像、模型、權重或結果。第三方軟體的實際位置仍依每台電腦的環境設定決定。
