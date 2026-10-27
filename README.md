# FR3_pipeline

用同一個操作視窗完成 **RGB-D 輸入 → Trellis 建模 → 尺度校正 → SAM6D 姿態估計 → 結果報告**。日常不需開啟原始碼、修改 Python 或切換 Conda 環境。

提供 **Windows 與 Linux 的整合入口**，共用建模、尺度校正、SAM6D 與結果報告。Windows + NVIDIA RTX 4060 Ti 16 GB 已實測完整模型流程；Linux 目標為 Ubuntu 22.04 x86_64 + NVIDIA，已加入安裝與啟動程式，Linux GPU 完整流程仍待實機驗證，詳見 [驗證紀錄](docs/VALIDATION.md)。

| 系統 | 首次設定 | 日常執行 |
|---|---|---|
| Windows | 雙擊 `Setup_Pipeline.cmd` | 雙擊 `Run_Pipeline.cmd` |
| Linux 桌面 | 終端執行 `bash Setup_Pipeline.sh` | `bash Run_Pipeline.sh`，開啟同一套操作視窗 |
| Linux 伺服器 | 同上，可透過 SSH 安裝 | `bash Run_Pipeline.sh --config examples/mug/job.json` |

**Linux 使用者從 [LINUX.md：安裝到第一筆結果](docs/LINUX.md) 開始。** 每位協作者各自安裝一次，日常不需手動切換 Conda 或分別執行模型程式。

## 首頁只需要看這些

```text
FR3_pipeline/
  README.md            先讀專案說明
  Run_Pipeline.cmd     日常使用：雙擊開啟操作視窗
  Setup_Pipeline.cmd   首次／重新設定：雙擊開啟環境設定
  Run_Pipeline.sh      Linux 日常入口：桌面視窗或伺服器執行
  Setup_Pipeline.sh    Linux 首次整合安裝及前置檢查
  docs/                新手指南、輸入規格與維護說明
  examples/            可直接載入的範例
  internal/            內部程式與安裝工具，日常不用逐一開啟
```

`.github/`、`.gitignore`、`.gitattributes` 是 GitHub 自動測試與版本管理需要保留的設定。完整檔案用途見 [專案結構](docs/PROJECT_STRUCTURE.md)。

**兩個 Run 檔案的差別：** `Run_Pipeline.cmd` 是給使用者雙擊的啟動入口；`internal/run_pipeline.py` 是操作視窗背後串接模型流程的 Python 主程式。一般使用者用前者即可。

`Setup_Pipeline.cmd` 是整合設定入口；SAM6D 與 Trellis 各自的安裝 `.ps1` 已集中到 internal/windows，會由整合安裝呼叫。

## Windows 從哪裡開始？

**Run_Pipeline.cmd 是本專案的 Windows 啟動檔**，放在下載並解壓縮後的專案根目錄，與這份 README.md 同層。不是在 GitHub 網頁上點選執行，也不需要開啟它修改內容。

1. 取得私人儲存庫權限後，按 GitHub **Code → Download ZIP** 並完整解壓縮，或用 Git clone。
2. 在 Windows 檔案總管開啟解壓後的專案資料夾。
3. 找到 **Run_Pipeline.cmd**，用滑鼠左鍵連按兩下。副檔名隱藏時可能只顯示 Run_Pipeline，類型為「Windows 命令指令碼」。
4. **第一次／路徑失效**：先出現「首次設定／環境設定」視窗，提供整合安裝或選取既有環境兩條路徑。通過 GPU 檢查後儲存。
5. **之後每次**：同一個啟動檔直接開啟操作視窗，選資料並執行。重新設定可使用視窗內的「首次設定／環境設定」。

**新使用者請依 [新手指南：從下載到第一筆辨識](docs/QUICKSTART.md) 操作。**

## 在一個視窗完成工作

| 步驟 | 使用者操作 | 程式自動完成 |
|---|---|---|
| 1. 輸入 | 按「匯入 RGB-D 資料夾」，或分別選 RGB、原始深度與相機參數 | 載入檔案；相機參數可在視窗填寫並儲存 |
| 2. 建模照片 | 按「使用場景 RGB 建模」，或選另外拍攝的 RGB/RGBA | 同圖建模時沿用目標遮罩去背 |
| 3. 物件與尺度 | 框選目標並選 RGB-D 估計，或填實際量測尺寸 | 產生遮罩、生成網格、校正尺度 |
| 4. 執行 | 按「檢查輸入」，再按「執行完整流程」 | 模板生成、SAM6D 分割/姿態估計、觀測一致性檢查 |
| 5. 結果 | 按「查看結果報告」 | 開啟 report.html，顯示疊圖、尺寸、位置及失敗原因 |

按「儲存設定」可保存本次選擇，下次「載入設定」即可，不用手改 JSON。

**先試範例：** 操作視窗的「載入範例」會讀取 [examples/mug](examples/mug) 的參考照片、不同視角 RGB-D、內參及目標框，不依賴任何人的桌面路徑。第一次仍需完成環境安裝。

## 要準備什麼？

完整流程需要 **RGB + 對齊的原始深度 + 對應相機內參**。建模照片可以直接使用 RGB-D 中的 RGB，也可以另外提供。

```text
my_object/
  rgb.png
  depth.png        原始 16-bit 單通道深度；也可用 depth.npy
  camera.json      相機內參與深度比例，可在視窗建立
  reference/       選用：另外拍的建模照片
    view_01.png
```

只有 RGB 無法完成目前這套 SAM6D 姿態估計。深度預覽、偽彩色圖及截圖不能代替原始深度。內參需由相機 SDK 或標定取得，不能從一般照片自動猜出。詳見 [輸入規格](docs/INPUTS.md)。

## 首次安裝與多人使用

以下是 Windows 安裝方式；Linux 的系統套件、驅動、安裝與環境註冊步驟集中在 [LINUX.md](docs/LINUX.md)。兩邊有各自的環境規格與啟動器，後續操作和輸出格式相同。

- **新電腦：整合安裝**。先準備 Git、Conda、NVIDIA 驅動、VS Build Tools 2022（MSVC 14.38 + Windows SDK），再按「檢查前置條件」及「安裝整套環境」。程式依序準備 SAM6D、獨立 CUDA 編譯套件、Trellis、權重與 Blender，檢查 GPU 後保存路徑。
- **已有環境：選取位置**。用選檔按鈕指定兩個模型環境及 Blender，再按「GPU 檢查、儲存並完成」。

首次需要多 GB 下載與磁碟空間。系統驅動、Conda、Git 與 VS 元件仍需先完成安裝，可能需要管理員協助；整合安裝不會代替使用者接受系統軟體授權。全新電腦安裝仍需現場驗證，不能把本機通過視為所有硬體皆可用。

私人儲存庫由擁有者到 **GitHub Settings → Collaborators → Add people** 邀請協作者。每位使用者使用自己的環境與資料。維護人員參考 [SETUP.md](docs/SETUP.md)，一般使用者不需逐一執行模型程式。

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

- Trellis 輸出三角網格，尚非 STEP/IGES 或參數化 CAD；本版模板採代表色，沒有 UV 貼圖。
- RGB-D 尺度是部分可見表面的估計，會受遮擋及生成形狀影響；已測範例仍曾有約 20% 的最大尺寸偏差，精密用途應採量測尺寸並確認幾何。
- 一致性不是對真值精度的保證，SAM6D 分數不是成功率。輸出尚未換算 FR3 基座座標，也未包含抓取控制。
- 多圖生成不保證優於單張，建議先用完整清晰的單張照片。

更多實測與限制：[VALIDATION.md](docs/VALIDATION.md)。來源版本：[THIRD_PARTY.md](docs/THIRD_PARTY.md)。
