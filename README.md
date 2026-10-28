# FR3_pipeline

用同一個操作視窗完成 **RGB-D 輸入 → Trellis 建模 → 尺度校正 → SAM6D 姿態估計 → 結果報告**。

本機自動版（2026-10-28）：提供 **物體建模 RGB＋場景 RGB＋原始深度＋相機參數**，程式自動去背建模照片、產生 mesh、沿用 SAM6D 分割與外觀比對找到目標、以深度校正尺度，再執行完整 SAM6D 姿態估計。預設不需手動框選、場景遮罩或輸入尺寸。此輪修改依要求先保留本機，詳見 [自動流程操作與限制](docs/AUTOMATIC_LOCAL.md)。

提供 **Windows 與 Linux 的整合入口**，共用建模、尺度校正、SAM6D 與結果報告。

| 系統 | 首次設定 | 日常執行 |
|---|---|---|
| Windows | 雙擊 `Setup_Pipeline.cmd` | 雙擊 `Run_Pipeline.cmd` |
| Linux 桌面 | 終端執行 `bash Setup_Pipeline.sh` | `bash Run_Pipeline.sh`，開啟同一套操作視窗 |
| Linux 伺服器 | 同上，可透過 SSH 安裝 | `bash Run_Pipeline.sh --config examples/mug/job.json` |

## Windows 從哪裡開始？

**Run_Pipeline.cmd 是本專案的 Windows 啟動檔**，放在下載並解壓縮後的專案根目錄，與這份 README.md 同層。不是在 GitHub 網頁上點選執行，也不需要開啟它修改內容。

1. 取得私人儲存庫權限後，按 GitHub **Code → Download ZIP** 並完整解壓縮，或用 Git clone。
2. 在 Windows 檔案總管開啟解壓後的專案資料夾。
3. 找到 **Run_Pipeline.cmd**，用滑鼠左鍵連按兩下。副檔名隱藏時可能只顯示 Run_Pipeline，類型為「Windows 命令指令碼」。
4. **第一次／路徑失效**：先出現「首次設定／環境設定」視窗，提供整合安裝或選取既有環境兩條路徑。通過 GPU 檢查後儲存。
5. **之後每次**：同一個啟動檔直接開啟操作視窗，選資料並執行。重新設定可使用視窗內的「首次設定／環境設定」。

**Linux 使用者從 [LINUX.md：安裝到第一筆結果](docs/LINUX.md) 開始。** 
**新使用者請依 [新手指南：從下載到第一筆辨識](docs/QUICKSTART.md) 操作。**

## 在一個視窗完成工作

| 步驟 | 使用者操作 | 程式自動完成 |
|---|---|---|
| 1. 輸入 | 按「匯入 RGB-D 資料夾」，或分別選 RGB、原始深度與相機參數 | 載入檔案；相機參數可在視窗填寫並儲存 |
| 2. 建模照片 | 按「選取物體建模 RGB」，選完整單一目標的照片 | SAM 自動去背，Trellis 生成未定尺度網格 |
| 3. 物件與尺度 | 保持預設「自動尋找目標與校正尺度」 | SAM6D 自動分割及外觀比對，再以目標深度估計尺度 |
| 4. 執行 | 按「檢查輸入」，再按「執行完整流程」 | 模板生成、SAM6D 分割/姿態估計、觀測一致性檢查 |
| 5. 結果 | 按「查看結果報告」 | 開啟 report.html，顯示疊圖、尺寸、位置及失敗原因 |

按「儲存設定」可保存本次選擇，下次「載入設定」即可，不用手改 JSON。

**先試範例：** 操作視窗的「載入範例」會讀取 [examples/mug](examples/mug) 的物體照片、不同視角場景 RGB-D 及內參，以自動模式執行，不依賴任何人的桌面路徑。

## 要準備什麼？

自動流程需要 **單一目標的建模 RGB + 場景 RGB + 對齊的原始深度 + 對應相機內參**。建模照片與場景可以是不同視角；若只提供整張多物件場景，程式無法知道你要生成哪一個物件。

```text
my_object/
  rgb.png
  depth.png        原始 16-bit 單通道深度；也可用 depth.npy
  camera.json      相機內參與深度比例，可在視窗建立
  reference/       物體建模照片；也可在視窗另外選取
    view_01.png
```

只有 RGB 無法完成目前這套 SAM6D 姿態估計。深度預覽、偽彩色圖及截圖不能代替原始深度。內參需由相機 SDK 或標定取得，不能從一般照片自動猜出。詳見 [輸入規格](docs/INPUTS.md)。

## 產物與限制

| 結果檔案 | 用途 |
|---|---|
| report.html | 給操作人員看的摘要、疊圖與日誌連結 |
| pose_overlay.png | 選定模型包圍盒投影到 RGB |
| cad/model_mm.ply、cad/model_m.glb | 毫米 PLY 給 SAM6D；公尺 GLB 供檢視/交換 |
| pose.json | 相機座標下的 R、t_mm、T_camera_object_m |
| scale_report.json、pose_validation.json | 尺度與候選檢查細節 |
| run_status.json、各階段.log | 完成狀態、時間與錯誤 |

每次保存到新的 runs/ 子目錄，模型模板可快取重用。只有整套與一致性檢查通過，才會有 completed=true 的正式結果。

- Trellis 輸出三角網格，本版模板採代表色，沒有 UV 貼圖。
- RGB-D 尺度是部分可見表面的估計，會受遮擋及生成形狀影響；已測範例仍曾有約 20% 的最大尺寸偏差，精密用途應採量測尺寸並確認幾何。
- 一致性不是對真值精度的保證，SAM6D 分數不是成功率。
- 多圖生成不保證優於單張，建議先用完整清晰的單張照片。

