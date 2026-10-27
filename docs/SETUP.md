# 安裝、維護與開發者參考

Windows 一般使用者請看 [新手指南](QUICKSTART.md)，雙擊 Run_Pipeline.cmd；Linux 安裝、桌面與無介面操作請看 [LINUX.md](LINUX.md)。以下主要是 Windows 維護與除錯方式，不是日常必要步驟。

## 支援版本與整合安裝

已驗證 Windows + RTX 4060 Ti 16 GB。SAM6D 使用 Python 3.9.23、Torch 2.0.0 cu118；Trellis 使用 Python 3.10、Torch 2.5.1 cu124、xformers 0.0.28.post3、Kaolin 0.17、spconv 2.3.8。兩個模型依序在不同程序執行，不需手動切換。

internal/windows/Install_Pipeline.ps1 串接所有專案安裝步驟，首次設定視窗會代為呼叫。前置軟體是 Git、Conda、NVIDIA 驅動、VS Build Tools 2022（MSVC v143 14.38、Windows SDK）。它會在獨立環境安裝 CUDA 11.8 編譯套件，不必另改系統 CUDA。

```powershell
.\internal\windows\Install_Pipeline.ps1 -CheckOnly
.\internal\windows\Install_Pipeline.ps1
.\internal\windows\Install_Pipeline.ps1 -RuntimeRoot D:\FR3_runtime -CondaExe D:\miniconda3\Scripts\conda.exe
```

CheckOnly 不安裝、不改設定。預設目錄為使用者 LocalAppData/FR3_pipeline/runtime，GPU 檢查通過後才儲存設定。支援偵測常見 Anaconda/Miniconda/Miniforge，及 VS Installer 記錄的 MSVC 14.38。會偵測 GPU compute capability，但固定版本不能保證支援所有新舊 GPU。

Blender 3.3.1 取自官方站，依官方 SHA256 manifest 核對 ZIP：9d88224e3be283730af0f4388573eb3019bb0aa40c0b77a8350019fb34afe9d8。Trellis 權重固定 revision；SAM6D 依 environment/sam6d-weights.json 的本機既有 SHA256 基準核對。

Setup_SAM6D.ps1、Setup_Trellis.ps1 保留作維護子步驟。**乾淨的新電腦完整安裝尚未重跑驗證**；本機前置條件偵測、設定視窗及既有環境 GPU 檢查分開驗證，不混稱全新安裝已通過。

## 系統前置軟體

- [Conda 官方 Windows 安裝](https://docs.conda.io/projects/conda/en/stable/user-guide/install/windows.html)
- [Git for Windows](https://git-scm.com/downloads/win)
- [NVIDIA 驅動](https://www.nvidia.com/Download/index.aspx)
- [VS Build Tools 元件清單](https://learn.microsoft.com/en-us/visualstudio/install/workload-component-id-vs-build-tools?view=vs-2022)：C++ Build Tools、MSVC v143 14.38 x64/x86、Windows SDK
- [Blender 3.3 官方下載](https://download.blender.org/release/Blender3.3/)

學校/公司政策限制時，請管理員先完成系統軟體；整合安裝不代為接受授權或繞過政策。

## 設定與 CLI

首次設定視窗保存根目錄的 settings.local.json。internal/config/settings.example.json 與 job.example.json 供無介面部署使用，複製到根目錄再填入自己的路徑。設定相對路徑相對於設定檔，工作相對路徑相對於工作 JSON。sam6d_root 直接包含 Instance_Segmentation_Model 與 Pose_Estimation_Model。

```powershell
.\Setup_Pipeline.cmd
& '你的sam6d/python.exe' internal/scripts/doctor.py
.\Run_Pipeline.cmd -Config .\examples\mug\job.json -Check
.\Run_Pipeline.cmd -Config .\examples\mug\job.json
```

doctor 執行實際 GPU kernels；-Check 只檢查工作的檔案與數值，不執行模型。internal/run_pipeline.py 可加 --prepare-only 只建立/校正模型；--output 指定全新目錄。existing_mesh 可重用前次原始網格。程式不覆蓋既有 run；模型、尺度或渲染來源改變後重建模板。

## 共用與測試

私人庫由擁有者在 GitHub Settings → Collaborators 邀請人員。取得程式權限與安裝本機環境是不同步驟；下載程式不等於已下載權重。

- Git 保存程式、說明、版本、測試、小型模擬範例。
- data/、runs/、cache/、third_party/、權重、安裝檔及 *.local.json 不提交。大型資料另放 NAS 或團隊資料空間。
- 不上傳 Conda/Blender 目錄，舊桌面資料夾不是新使用者的必要路徑。
- 修改走 feature branch 與 PR；CPU、Windows 啟動及 GPU 測試分開記錄。

```powershell
python -m pip install -r internal/requirements.txt
python -m unittest discover -s internal/tests -t internal -v
powershell -NoProfile -STA -File internal/windows/Configure.ps1 -SelfTest
```

## 故障排除

| 現象 | 處理 |
|---|---|
| 找不到 Run_Pipeline | 完整解壓 ZIP，到與 README.md 同層的根目錄，顯示副檔名 |
| 前置條件出現 false | 補齊對應系統軟體，可用設定視窗的官方連結 |
| 缺少 MSVC 14.38 | VS Installer → 修改 Build Tools → 個別元件，選指定工具與 SDK |
| 找不到 Conda | 在設定視窗選 Scripts/conda.exe，支援自訂路徑 |
| GPU/DLL 失敗 | 用設定視窗重選環境並檢查 GPU；核對固定版本 |
| 尺度/姿態被拒絕 | 看結果報告，修正目標、深度單位、量測尺寸或生成幾何 |
| 多圖生成變形 | 先試清晰完整的單張 RGBA，多圖不保證改善 |
| GPU 記憶體不足 | 關閉其他 GPU 工作，維護人員可將 pem_batch_size 改為 1 |

更多規格與來源：[INPUTS.md](INPUTS.md)、[VALIDATION.md](VALIDATION.md)、[THIRD_PARTY.md](THIRD_PARTY.md)。
