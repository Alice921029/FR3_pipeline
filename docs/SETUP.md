# 安裝與共用

已驗證的日常執行平台：Windows、NVIDIA RTX 4060 Ti 16 GB。兩個模型在不同 Python 子程序執行，依序釋放 GPU。第一次安裝需下載數 GB 權重；日常使用已保存的本機權重。

## 這台電腦

`settings.local.json` 已指向原有 SAM6D、TRELLIS_Windows、Blender。雙擊根目錄 `Run_Pipeline.cmd`。
原始三個資料夾保留，程式與實驗資料分離。移動舊資料夾後要更新設定路徑。

可重新偵測現有環境（只在 settings.local.json 不存在時建立）：

```powershell
python scripts/configure_local.py
```

## 同事的電腦

1. 由儲存庫擁有者到 GitHub `Settings → Collaborators → Add people` 邀請同事；私人儲存庫需要接受邀請。
2. Clone：`git clone https://github.com/Alice921029/FR3_pipeline.git`。
3. 安裝 Git、Anaconda/Miniconda、NVIDIA 驅動、Blender 3.3.1。獨立 Blender 用來渲染模板，不需把 SAM6D 裝到 Blender 或 Isaac Sim。
4. 若已有可用模型環境，直接由 `settings.example.json` 複製為 `settings.local.json` 並填入路徑。
5. 若沒有模型環境，依下面方式安裝。安裝腳本提供重建方式；本次沒有在全新電腦上重新驗證整套安裝。

### TRELLIS

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup_Trellis.ps1
```

固定 Python 3.10、Torch 2.5.1 cu124、xformers 0.0.28.post3、Kaolin 0.17、spconv 2.3.8。使用原生 Windows 預編譯套件及固定原始碼版本。腳本另準備 U2Net，供沒有 alpha 的 RGB 去背；含多個物體的參考圖請先提供對應遮罩，或裁出單一物體。

### SAM-6D

安裝 CUDA Toolkit 11.8 與 Visual Studio C++ Build Tools。以 **x64 Developer PowerShell** 執行（本機已驗證 MSVC 14.38、Windows SDK 22621）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Setup_SAM6D.ps1
```

預設為 RTX 4060 Ti 的 compute capability 8.9；不同顯卡請改 `-CudaArchitectures`。腳本建立 Python 3.9.23 環境、安裝套件、取得固定 SAM6D 程式碼與修正、編譯 PointNet2 並下載權重。若使用其他 CUDA、Torch 或 Python，既有 wheel 不能保證相容。

`environment/sam6d-weights.json` 記錄本機既有權重 SHA256 基準，下載時核對。PEM 使用官方提供的 Google Drive 檔案；其他 checkpoint 取自 Meta 官方網址。若 Google Drive 限流，待恢復後重試，不要用任意同名檔替代。

### 設定與檢查

設定的相對路徑相對於該設定檔；工作的相對路徑相對於工作 JSON。設定中的 sam6d_root 應直接包含 `Instance_Segmentation_Model`、`Pose_Estimation_Model`。設定不保存密碼或 API key。

```powershell
& '你的sam6d/python.exe' scripts/doctor.py
& '你的sam6d/python.exe' run_pipeline.py --config my_object.local.json --check
```

doctor 會分別執行 PointNet2、xformers、spconv GPU 運算；`--check` 只檢查指定工作的檔案、單位契約與設定，不代表已執行推論。

## 維護規則

- 共用程式、環境規格、測試、使用說明進 Git。
- `data/`、`runs/`、`cache/`、權重、安裝程式、每台電腦的 `*.local.json` 不進 Git；資料集另外放團隊 NAS 或指定資料儲存空間。
- 不要把 Conda、Blender、checkpoint 目錄直接上傳 GitHub。模型改變會自動更換模板快取索引；快取另驗證內容 hash 及 XYZ 重投影。
- 使用 feature branch 提交修改及 PR；CPU 測試由 GitHub Actions 執行，GPU 流程需要在有相同環境的電腦驗證。
- 目前只建立私人儲存庫，尚未邀請任何協作者；需要同事 GitHub 帳號才能指定人員。

## 故障排除

| 現象 | 處理 |
|---|---|
| Windows 開啟 Microsoft Store | 用設定中的 Python，或雙擊 Run_Pipeline.cmd；不要使用 WindowsApps 的 python.exe |
| CUDA/PointNet2 DLL 錯誤 | 確認 SAM6D 是 Python 3.9 + Torch cu118；重新在 x64 Developer PowerShell 編譯 |
| TRELLIS 缺少權重/背景去除模型 | 執行 Setup_Trellis.ps1；RGBA 圖會直接使用 alpha |
| 記憶體不足 | 關閉其他佔 GPU 的工作，將 pem_batch_size 調成 1；本程式不會自行關閉其他應用程式 |
| depth_fit 被拒絕 | 看 scale_report.json；修正遮罩、確認深度單位，改善參考圖，或提供實際量測尺寸 |
| 生成物體扁平或形狀錯誤 | 先試清晰單張 RGBA；多圖條件生成不保證改善。保留 seed 及生成日誌比較 |
| SAM6D 選到背景 | 框選目標或提供單通道目標遮罩；檢查 pose_validation.json，模型形狀/外觀也會影響辨識 |
| 深度一致性未通過 | 不會輸出正式 pose.json；查看原始 SAM6D 候選、尺度、模型及疊圖，勿以模型分數當準確率 |

官方來源：[TRELLIS](https://github.com/microsoft/TRELLIS)、[SAM-6D](https://github.com/JiehongLin/SAM-6D)、[Blender 3.3](https://download.blender.org/release/Blender3.3/)。
