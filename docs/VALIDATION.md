# 驗證紀錄

日期：2026-10-24（Asia/Taipei）。硬體：Windows、RTX 4060 Ti 16 GB。

## 實際 GPU 完整流程

工作 `20261024_163452_095830_mug_demo` 使用一張既有馬克杯 RGBA 作參考，另使用不同視角的 RGB-D query。程式以畫面目標框呼叫 SAM 產生遮罩，沒有讀取 `evaluation_target_mask.png` 或真值姿態來選答案。

| 步驟 | 秒 |
|---|---:|
| SAM 目標遮罩 | 6.04 |
| Trellis 程序（含載入、檢查權重及匯出） | 33.83 |
| 42 視角模板 | 18.90 |
| SAM6D 分割 | 17.42 |
| SAM6D PEM | 6.10 |

從輸入快照到完成約 92 秒；包含尺度擬合、模板核對等額外時間。這是單次模擬資料的實測，不代表所有場景效能。

RGB-D 尺度擬合：近似遮罩 IoU 0.791、表面距離 median 1.85 mm、深度差 median 6.58 mm。選定 SAM6D 姿態的近似 IoU 0.785、表面距離 median 1.19 mm、深度差 median 3.05 mm。這些是與觀測的一致性指標，**不是對真值的姿態或尺寸精度**。

![SAM6D 選定模型包圍盒投影](assets/mug_pose.png)

有一個實際限制需要保留：此模型的尺度擬合後最大軸向尺寸約 140.8 mm，而原始 Isaac 資產記錄的最大邊約 117.0 mm，相差約 20%。生成形狀、局部座標方向與單視角可見表面均會影響比較及尺度擬合。不能因為觀測一致性通過就聲稱模型已精確還原實物尺寸；精密用途應用量測尺寸校正，並改善生成幾何。

完整數值見 [validation.json](validation.json)。完整影像、原始模型與日誌保存在本機 runs/，不隨 Git 上傳。

## 發現後已處理的失敗

- 四張參考圖的 Trellis 多圖條件生成出現過扁平模型；尺度檢查拒絕了該模型。示範改用清晰單張 RGBA，多圖功能仍保留供比較。
- 初版直接取最高 SAM6D 評分時，曾選到背景候選。因此加入目標 proposal 篩選與模型/深度/遮罩一致性檢查，正式 pose.json 只從通過檢查的候選產生。
- 點雲 z-buffer 採局部像素格保留前表面，避免稀疏表面樣本讓背面穿透並誤算深度殘差；尺度取樣固定 seed。

## 自動測試與本機檢查

11 項 CPU 測試通過，涵蓋深度單位、PNG 位深、RGB-D 尺寸、不合法內參/深度、目標遮罩、等比例尺寸、similarity 旋轉/尺度、解析合成 cuboid 的部分可見表面尺度擬合、RLE 像素順序，以及背景偏移姿態拒絕。

另外通過 Python 語法編譯、PowerShell 語法解析、GUI 建構與工作設定序列化，以及四個 SAM6D checkpoint 的 SHA256 核對。GUI 的建構檢查不等同逐個人工操作所有檔案選擇對話框。

未驗證：在乾淨的新 Windows 電腦上完整重新安裝、實機物體真值精度、所有物體類別、嚴重遮擋、真實鏡面/透明物體，以及 FR3 手眼校正與抓取控制。

## 給其他使用者的操作流程驗證

同日新增首次設定視窗、整合安裝入口、RGB-D 資料夾匯入、相機參數表單、同圖目標遮罩建模，以及 HTML 結果報告。範例 RGB/RGBA、原始深度、內參與工作設定已放在 examples/mug，可隨 Git clone/ZIP 一起取得。

以範例設定 examples/mug/job.json 完整重跑，工作 `20261024_170702_188105_mug_example` 完成並產生 report.html，全程約 112 秒：目標遮罩 7.41 秒、Trellis 41.33 秒、模板 22.48 秒、分割 21.65 秒、姿態 7.06 秒，其餘為輸入/尺度/驗證等時間。

20 項 CPU 測試通過，新增覆蓋資料夾辨識、可攜式範例、相機參數、同圖去背、不將場景遮罩誤套其他視角、失敗報告及未填量測尺寸的 RGB-D 模式。Windows 測試另確認路徑驗證、安裝 CheckOnly 無寫入、設定視窗建構、既有設定保留；主視窗的範例載入與同圖選取也已驗證。MSVC 14.38 的自動開發環境初始化在本機通過。

這些檢查沒有重新下載並安裝全新模型環境，也不等於逐個人工操作所有原生對話框；首次乾淨安裝仍維持未驗證的標示。

## 首頁目錄整理後的驗證

內部 Python、安裝工具、環境規格與測試集中到 internal/，首頁保留兩個 .cmd 入口。21 項測試通過，包含入口檔確實指向存在的內部腳本；Windows 設定視窗、安裝前置檢查、主視窗範例載入、文件連結及 Run_Pipeline.cmd 輸入檢查也通過。

由根目錄 Run_Pipeline.cmd 實際執行既有模型辨識，工作 `20261024_223438_650444_mug_reuse` 完成，沿用模板快取，產生正式姿態與 report.html，全程約 38 秒。此次重用先前生成的模型，沒有重新執行 Trellis 生成或首次安裝。

## Windows／Linux 整合入口（2026-10-27）

Ubuntu 22.04 / Python 3.10 的 [GitHub Actions 驗證](https://github.com/Alice921029/FR3_pipeline/actions/runs/40482465220) 通過：30 項 CPU／契約測試、兩個 .sh 的 Bash 語法、Xvfb 下實際建構操作視窗與 Linux 設定視窗、載入附帶範例。CI 也已擴充 Python 3.9 與 3.10，以覆蓋兩個模型環境的 Python 版本。

Linux 測試包含透過根目錄 .sh 啟動真實輸入檢查、相對路徑工作與資料夾／物件框兩條路徑、含空白的專案路徑、參數及失敗退出碼傳遞、無桌面提示、環境函式庫隔離、唯讀前置檢查、檢查失敗保留原設定，以及 Blender 解壓路徑／連結檢查。輸入檢查測試使用空的模型佔位檔，只驗證輸入與路徑，不執行或假造模型推論；前置條件測試模擬驅動等系統資訊，不代表 CI 安裝了 GPU 環境。

Windows 本機：22 項適用測試通過，8 項 Linux 專用測試略過；主視窗、Linux 設定視窗的建構檢查、既有 Windows 設定／安裝前置檢查與根目錄輸入檢查通過。SAM6D PointNet2、Trellis xformers 與 spconv 的真實 CUDA 核心檢查通過。

共用環境處理調整後，另由 Run_Pipeline.cmd 從 examples/mug/job.json 完整重跑，工作 `20261027_173644_887168_mug_example` 產生 completed=true，未使用模板快取：

| 階段 | 秒數 |
|---|---:|
| SAM 目標遮罩 | 6.633 |
| Trellis 生成網格 | 36.584 |
| Blender 42 張模板 | 18.962 |
| SAM6D 分割 | 18.291 |
| SAM6D 姿態 | 6.516 |
| 含其他處理的總時間 | 98.340 |

尺度估計接受，但最大模型邊長仍約 140.84 mm，保留先前約 20% 尺寸偏差的限制。觀測一致性通過不能替代真值精度驗證。摘要另存 [cross_platform_validation.json](cross_platform_validation.json)。

**尚未驗證：Linux NVIDIA 實機上的首次整合安裝與完整 GPU 推論、乾淨新 Windows 電腦的全新安裝。** 本機 Windows 通過與 Ubuntu CPU／視窗 CI 均不能代替這兩項。Linux 部署時需依 [LINUX.md 的驗收步驟](LINUX.md#6-跨系統協作與驗收) 實跑安裝、doctor 與完整範例，再記錄機器規格及結果。

## Windows 設定完成按鈕修正（2026-10-28）

在 Windows PowerShell 5.1 重現：Start-Process -PassThru 啟動背景程式，若未先保留 process handle，結束後即使 HasExited=true，ExitCode 仍可能是 null。原設定視窗將 null -ne 0 判成失敗，造成 GPU 檢查已成功卻沒有儲存設定。

修正為啟動後立即保留 handle，取得實際退出碼再儲存；設定尚未有效儲存時停用「完成設定」，背景完成處理異常時顯示錯誤。Setup_Pipeline.cmd 改由 Launch.ps1 -Configure 啟動，完成設定後會進入主視窗。

Windows 測試新增真正的 WinForms 訊息迴圈與背景程式：成功退出 0 會儲存設定、啟用並點擊 Finish，以 OK 關閉；退出 17 會保留原設定，不會被當成成功。本機另以實際 SAM6D/Trellis GPU 檢查執行同一視窗流程，結果 exit_code=0、settings_saved=true、finish_clicked=true。這次驗證設定流程，未重新執行模型生成與姿態估計。
