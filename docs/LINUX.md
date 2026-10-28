# Linux：從安裝到第一筆結果

Linux 與 Windows 使用同一套流程與操作視窗。`.cmd` 是 Windows 入口，`.sh` 是 Linux 入口；首次安裝後，不需要逐一啟動 Trellis、SAM6D 或切換環境。

## 1. 支援目標與前置軟體

這份安裝配方針對 **Ubuntu 22.04、x86_64、NVIDIA GPU**。以 16 GB VRAM 作為目前已驗證 Windows 案例的參考；不同物件、照片數及顯示占用會影響顯存需求。GPU compute capability 需介於 7.5～9.0；RTX 50 系列、Jetson/ARM、AMD、macOS、CPU-only 未納入此固定環境配方。

先準備：

- NVIDIA Linux 驅動 **550.54.14 或更新**；執行 `nvidia-smi` 應看到 GPU。
- Miniconda／Anaconda，`conda --version` 可執行。無須事先 `conda activate`。
- 系統 Python 3.10（Ubuntu 22.04 預設）、Git、GCC/G++ 11、Make 與圖形共享函式庫。無桌面伺服器也需要 Blender/Open3D 的共享函式庫。
- 至少 **35 GiB 可用空間**，後續輸出與快取會持續增加；首次需下載多 GB 模型與套件。

Ubuntu 22.04 可請系統管理員先安裝：

```bash
sudo apt-get update
sudo apt-get install -y python3 git gcc-11 g++-11 make \
  libgl1 libegl1 libxrender1 libxi6 libxxf86vm1 libxfixes3 libxcursor1 libxrandr2 libgomp1 \
  xdg-utils fonts-noto-cjk
```

驅動與 Conda 請依系統管理規範安裝。整合安裝器不會自動執行 sudo、修改系統 CUDA 或安裝驅動；它會在 SAM6D 自己的 Conda 環境放入 CUDA 11.8 編譯套件。

## 2. 下載與一次安裝

擁有私人儲存庫權限後：

```bash
git clone https://github.com/Alice921029/FR3_pipeline.git
cd FR3_pipeline
bash Setup_Pipeline.sh --preflight
bash Setup_Pipeline.sh
```

`--preflight` 只檢查系統、驅動、函式庫、編譯器與空間，不下載或安裝模型，也不代表 GPU 推論已通過。正式安裝依序：

```text
SAM6D 獨立環境 + CUDA 11.8 編譯 PointNet2 + 固定版源碼與權重
  → Trellis 獨立環境 + 固定版源碼、網格權重與去背模型
  → Blender 3.3.1（SHA256 核對）
  → 範例輸入檢查 + 兩套環境的實際 CUDA 核心檢查
  → 通過後才儲存 settings.local.json
```

安裝紀錄在 `third_party/linux/setup.log`。中斷後修正錯誤，重新執行同一安裝指令；已核對的模型快取可沿用。安裝器只接管新空目錄或自己標記的 runtime，會保留使用者既有環境。設定檢查失敗時保留原設定，成功更新時備份為 `settings.previous.local.json`。

可另選空間較大的位置，路徑含空白時加引號：

```bash
bash Setup_Pipeline.sh --runtime-root /data/fr3-runtime --conda /opt/miniconda3/bin/conda
```

固定環境如下，**兩套 Python 不可合併安裝**：

| 環境 | Python | Torch / CUDA | 其他主要依賴 |
|---|---|---|---|
| SAM6D | 3.9.23 | 2.0.0 / 11.8 | xformers 0.0.18、GCC 11 編譯 PointNet2 |
| Trellis | 3.10 | 2.5.1 / 12.4 | xformers 0.0.28.post3、spconv 2.3.8、Kaolin 0.17.0 Linux wheel |

版本依本專案已使用的模型配方固定；Linux 完整 GPU 安裝及推論尚待實機驗證，不能把 CPU CI 或前置檢查視為完整模型測試。Kaolin 的對應 Linux wheel 取自 [NVIDIA 官方索引](https://nvidia-kaolin.s3.us-east-2.amazonaws.com/torch-2.5.1_cu124.html)，固定來源與版本記錄於 internal/scripts/fetch_sam6d.py 與 internal/linux/install.py 等安裝程式。

## 3. 日常使用：桌面視窗

在有桌面的 Linux 終端執行：

```bash
bash Run_Pipeline.sh
```

這會自動用 SAM6D 的 Python 開啟操作視窗。按「載入範例」→「檢查輸入」→「執行完整流程」→「查看結果報告」。使用自己的資料時，匯入場景 RGB-D 資料夾並選取單一目標物的建模 RGB；預設自動尋找目標及校正尺度，不需框選，操作同 [新手指南](QUICKSTART.md)。本機新版自動流程的 GPU 驗證平台目前為 Windows。

不需 `chmod`；上述 `bash …` 在下載 ZIP 後也可使用。若要 `./Run_Pipeline.sh`，可先執行 `chmod +x Run_Pipeline.sh Setup_Pipeline.sh`。Linux 檔案管理員對雙擊 `.sh` 的行為不同，因此以終端指令作為一致入口。

## 4. 無桌面／SSH：單一指令

先跑附帶範例：

```bash
bash Run_Pipeline.sh --config examples/mug/job.json --check
bash Run_Pipeline.sh --config examples/mug/job.json
```

自己的資料放成：

```text
my_object/
  rgb.png           場景 RGB
  depth.png         對齊的原始 16-bit 深度；也接受 depth.npy
  camera.json       相機內參與 depth_scale
  reference/        單一目標的建模影像；也可用 --reference 指定
    view_01.png
```

自動模式不必編輯程式或 JSON 工作檔：

```bash
bash Run_Pipeline.sh --input-dir /data/my_object --check
bash Run_Pipeline.sh --input-dir /data/my_object
# 建模照片存於其他位置時：
bash Run_Pipeline.sh --input-dir /data/my_object --reference /data/photos/target.png
```

建模照片需包含單一完整物件；場景可含其他物件。省略 --reference 時會讀 reference/ 或 reference.png，不會自動把整張場景用來建模。加入 `--box x1 y1 x2 y2`、`--mask /data/object_mask.png` 或真實量測的 `--size-mm` 時，會切換為手動模式；沒有這些參數時，忽略資料夾內的舊 mask.png，使用自動分割。相機參數仍須提供，格式見 [INPUTS.md](INPUTS.md)。

程式自動依序完成建模、尺度、模板、SAM6D、觀測一致性檢查與報告；失敗時回傳非零 exit code。`--check` 只核對輸入／路徑，不執行模型。每筆輸出存到新的 `runs/` 子目錄，失敗也有 `report.html` 與階段日誌；只有完整檢查通過才會標記 `completed=true`。

伺服器輸出可下載到 Windows 檢視 `report.html` 與 `pose_overlay.png`。本專案沒有 Web UI，也不需要為此啟動網路服務。

## 5. 已有 Linux 模型環境

不用重裝，可以直接註冊路徑，程式會先執行輸入與 GPU 檢查。SAM6D 源碼須包含本專案 patch，Trellis 需有同一格式的源碼及快取；任意上游環境不一定符合整合契約。

```bash
python3 internal/linux/entry.py configure \
  --sam6d-python /data/sam6d-env/bin/python \
  --sam6d-root /data/SAM-6D/SAM-6D \
  --trellis-python /data/trellis/env/bin/python \
  --trellis-root /data/trellis \
  --blender /data/blender-3.3.1-linux-x64/blender
```

有桌面與 Tkinter/Pillow 時，也可在操作視窗點「首次設定／環境設定」選擇位置。重新檢查環境：`bash Run_Pipeline.sh --doctor`。

## 6. 跨系統協作與驗收

- 共用 GitHub 的程式碼、相對路徑範例、相機規格與輸出格式；每台電腦各自產生 `settings.local.json`，不共用 Windows 的 `C:/...` 或 Linux 的 `/data/...` 路徑。
- `settings.local.json`、資料、權重、環境、快取與 runs 不會納入 Git。GUI 儲存的個人工作通常帶有本機絕對路徑，換機時重新匯入資料夾，或依範例改用相對工作路徑。
- Linux 的大小寫有區別：檔名使用 `rgb.png`、`depth.png`、`camera.json`；自訂工作檔可指定其他名稱。
- 第一次交付 Linux 機器時，請依序確認安裝結束、`--doctor` 通過、範例 `--check` 通過，以及完整範例產生 `completed=true`。GPU/驅動/各階段日誌需留存；若完整範例失敗，不應宣稱 Linux GPU 已驗收。
- RGB 單張無法提供真實尺度或完成這套 SAM6D；仍需對齊原始深度與內參。Trellis 產出三角網格而非 STEP/參數化 CAD。尺度估計與姿態精度限制見 [VALIDATION.md](VALIDATION.md)。

常見問題：無 DISPLAY 時使用 `--config`／`--input-dir`；缺少 `.so` 先確認上述系統套件；`nvidia-smi` 失敗先處理驅動；GPU 核心或 PointNet2 編譯失敗請附 `setup.log` 與 GPU 型號，避免自行混裝不同 Torch/CUDA 版本。
