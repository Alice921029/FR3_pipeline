# FR3_pipeline：已知 CAD ＋ 場景 RGB-D → SAM-6D 6D 姿態

輸入**物體的 CAD 模型**和**一張場景 RGB-D**（RGB、對齊的原始深度、相機內參），用 [SAM-6D](https://github.com/JiehongLin/SAM-6D) 估計物體在相機座標下的 6D 姿態（旋轉 R、平移 t）。

```text
CAD（mm／cm／m）──→ 轉成 mm、移到包圍盒中心 ──→ Blender 渲染 42 視角模板
                                                        │
場景 RGB + 深度 + 內參 ─────────────────────────→ SAM-6D ISM（分割＋模板比對）
                          （選用）目標框／遮罩 ──→ 只保留目標附近的候選
                                                        │
                                                 SAM-6D PEM（姿態估計）
                                                        │
                                      RGB-D 一致性檢查 → pose.json、疊圖、report.html
```

本儲存庫只包含 SAM-6D 這一段：執行程式、安裝工具和 8 個樣本。Trellis 建模、尺度校正和夾爪程式已經移除；舊的完整版本保留在 [`archive/full-pipeline-trellis`](https://github.com/Alice921029/FR3_pipeline/tree/archive/full-pipeline-trellis) 分支。

---

## 快速開始

### Windows

1. 下載儲存庫（Code → Download ZIP 後解壓縮，或 `git clone`）。
2. **第一次**：雙擊 `Setup_SAM6D.cmd`。它會：
   - 檢查前置軟體：Git、Conda、NVIDIA 驅動、VS Build Tools 2022（含 MSVC v143 **14.38** 與 Windows SDK）。
   - 建立 SAM-6D 環境、套用 patch、編譯 pointnet2、下載 4 個權重。
   - 下載 Blender 3.3.1，做 GPU 檢查，最後寫入 `settings.local.json`。
3. 跑一個樣本：

```powershell
.\Run_SAM6D.cmd samples\mug\job.json
```

完成後打開輸出資料夾（`runs\<時間>_mug\`）裡的 `report.html`。

**已經裝好 SAM-6D 的電腦**不用重新安裝：

1. 把 `pipeline\config\settings.example.json` 複製成專案根目錄的 `settings.local.json`，改成自己的路徑。
2. 補上缺少的 patch：`<sam6d_python> pipeline\scripts\fetch_sam6d.py --patch-existing <SAM-6D 儲存庫>`。
3. 執行 `.\Run_SAM6D.cmd --doctor` 檢查環境。

### Linux（x86_64）

```bash
bash Setup_SAM6D.sh                       # 需要 conda、git、gcc-11/g++-11、make、nvidia-smi
bash Run_SAM6D.sh samples/mug/job.json
```

### 常用指令

| 指令 | 用途 |
|---|---|
| `Run_SAM6D.cmd <job.json>` | 執行一個 job |
| `Run_SAM6D.cmd <job.json> --check` | 只檢查輸入與設定，不跑模型 |
| `Run_SAM6D.cmd --samples` | 跑全部 8 個樣本，並和真值比較，結果寫在 `runs\samples_<時間>\summary.md` |
| `Run_SAM6D.cmd --samples --only mug,banana` | 只跑指定的樣本 |
| `Run_SAM6D.cmd --doctor` | 用真的 CUDA kernel 檢查 SAM-6D 環境和 Blender |

Linux 把 `Run_SAM6D.cmd` 換成 `bash Run_SAM6D.sh`，參數相同。

---

## 輸入格式

每個物體一個資料夾，內容和 [`samples/`](samples) 相同：

```text
my_object/
├─ job.json
├─ cad/object.ply          PLY／OBJ／STL／GLB 都可以
└─ scene/
   ├─ rgb.png
   ├─ depth.png
   └─ camera.json
```

`job.json`（路徑相對於 job.json 所在的資料夾）：

```json
{
  "name": "my_object",
  "cad": {"path": "cad/object.ply", "units": "mm"},
  "scene": {"rgb": "scene/rgb.png", "depth": "scene/depth.png", "camera": "scene/camera.json"},
  "target": {"mask": null, "box": null},
  "template_color_rgb": [0.29, 0.61, 0.71]
}
```

| 欄位 | 說明 |
|---|---|
| `name` | 1–80 個英數字、`_` 或 `-` |
| `cad.units` | `mm`、`cm` 或 `m`。換算成 mm 後最大邊必須在 5–2000 mm，用來抓單位填錯 |
| `target`（選用） | 場景裡有外觀相似的物體時，用 `box: [x1, y1, x2, y2]`（RGB 像素座標）或 `mask`（單通道 PNG，非 0 為目標）指定目標；兩者擇一。不給的話由 SAM-6D 自己找 |
| `template_color_rgb`（選用） | 模板的代表色，數值 0–1（sRGB）。CAD 沒有貼圖時，填物體的主要顏色能明顯改善比對；預設是灰色 |

`camera.json`：

```json
{"cam_K": [fx, 0, cx, 0, fy, cy, 0, 0, 1], "depth_scale": 1.0}
```

- `depth_scale` 是**每個原始深度值代表幾毫米**：深度 PNG 一格 1 mm 就填 1.0；NPY 以公尺為單位就填 1000。
- 深度必須是 16-bit 單通道 PNG 或 2D NPY，0 代表無效。深度預覽圖、偽彩色圖或截圖都不能用。
- 深度要和 RGB 像素對齊、已去畸變，而且是沿光軸的 Z，不是到相機的距離。內參要對應對齊後的畫面。
- **只有 RGB 無法執行**：SAM-6D 的姿態估計需要深度點雲。

## 輸出

每次執行都寫到新的 `runs/<時間>_<name>/`，不會覆蓋舊結果：

| 檔案 | 內容 |
|---|---|
| `report.html` | 摘要、疊圖、失敗原因 |
| `pose.json` | 姿態（見下面） |
| `pose_overlay.png` | CAD 包圍盒投影到 RGB |
| `pose_validation.json` | 每個 PEM 候選的殘差、IoU、是否通過 |
| `sam6d_results/` | ISM／PEM 原始輸出與 SAM-6D 視覺化 |
| `cad/model_mm.ply` | SAM-6D 實際使用的 CAD（mm、置中） |
| `run_status.json`、`*.log` | 各階段時間、錯誤與 log |

`pose.json` 的主要欄位：

```json
{
  "R": [[...]], "t_mm": [x, y, z],
  "T_camera_object_m": "4x4，相對於置中後的 cad/model_mm.ply",
  "T_camera_cad_m": "4x4，相對於輸入 CAD 原本的座標系",
  "score": 0.71,
  "validation": {"median_depth_residual_mm": 2.1, "mask_iou_approx": 0.82, "accepted": true}
}
```

座標系是 OpenCV 相機座標（X 右、Y 下、Z 前），單位公尺，`p_camera = T · p_cad`。轉到世界／手臂座標要再乘上相機外參。`score` 是 SAM-6D 分數，**不是機率**。

只有 PEM 候選通過 RGB-D 一致性檢查（深度殘差、表面殘差、投影 IoU），`run_status.json` 才會是 `completed: true`；否則流程停止，並在 `report.html` 寫出原因。

---

## 樣本

[`samples/`](samples) 有 8 個 Isaac Sim 場景，每個都附 CAD、RGB-D、內參、真值和先前的結果：

| 樣本 | 平移誤差 | 旋轉誤差 | 備註 |
|---|---|---|---|
| banana | 1.39 mm | 0.46° | |
| baseball | 1.36 mm | 不計 | 球體 |
| cookie_box | 2.22 mm | 1.05° | |
| mug | 1.36 mm | 0.50° | |
| mustard_bottle | 1.32 mm | **179.78°** | 已知失敗：估成上下顛倒，一致性檢查仍然通過 |
| power_drill | 2.56 mm | 0.84° | |
| rubiks_cube | 1.47 mm | 0.29° | 計入立方體對稱 |
| soup_can | 2.78 mm | 1.33° | 只比較圓柱軸 |

以上是 2026-11-23 用本儲存庫 `Run_SAM6D.cmd --samples` 在 Windows 11 + RTX 4060 Ti 16GB 上的結果，8/8 完成，和各樣本 `reference_result/` 的先前結果相差不到 0.4 mm、0.8°。這次執行中，pointnet2 純 PyTorch 版和編譯版都用到了，結果一致。每個樣本約 50–65 秒：模板渲染約 12–18 秒（同一個 CAD 第二次執行會用快取）、分割約 25–32 秒、姿態約 7–15 秒。
詳見 [samples/README.md](samples/README.md)。

---

## 環境

| 項目 | 版本 |
|---|---|
| SAM-6D 原始碼 | `JiehongLin/SAM-6D` commit `1c2543b`，加上本專案的 2 個 patch |
| Python | 3.9.23（獨立的 Conda 環境） |
| PyTorch | 2.0.0 + CUDA 11.8、torchvision 0.15.1、xformers 0.0.18 |
| 其他套件 | [`pipeline/environment/sam6d-requirements.txt`](pipeline/environment/sam6d-requirements.txt) |
| 權重 | SAM ViT-H、DINOv2 ViT-L/14、MAE ViT-B、SAM-6D PEM（sha256 記錄在 `sam6d-weights.json`） |
| Blender | 3.3.1（只用來渲染模板） |
| 已驗證 GPU | Windows 11 + RTX 4060 Ti 16GB |

`settings.local.json`（每台電腦各自一份，不會上傳到 GitHub）：

```json
{
  "sam6d_python": "C:/.../envs/sam6d/python.exe",
  "sam6d_root": "C:/.../SAM-6D/SAM-6D",
  "blender": "C:/.../blender-3.3.1-windows-x64/blender.exe",
  "pem_batch_size": 2,
  "pointnet2_backend": "auto"
}
```

- `sam6d_root` 要指到直接含 `Instance_Segmentation_Model` 和 `Pose_Estimation_Model` 的那一層。
- `pem_batch_size`：GPU 記憶體不足時調小。
- `pointnet2_backend`：`auto` 會先試編譯版的 pointnet2，載入失敗就改用 `pipeline/pointnet2_torch` 的純 PyTorch 版。Windows 的「智慧型應用程式控制」會封鎖本機編譯的 `_ext.pyd`，這時會自動改用 PyTorch 版。

## 專案結構

```text
README.md
Setup_SAM6D.cmd / .sh       第一次安裝
Run_SAM6D.cmd / .sh         執行
samples/                    8 個樣本（CAD + 場景 RGB-D + 真值 + 先前結果）
docs/TECHNICAL.md           各階段、檔案介面、patch、門檻、已知限制
pipeline/
├─ run_sam6d.py             主程式
├─ run_samples.py           跑全部樣本並評估
├─ evaluate.py              和真值比較
├─ fr3/                     各步驟模組
├─ pointnet2_torch/         純 PyTorch 版 pointnet2
├─ environment/             套件版本、SAM-6D patch、權重 sha256
├─ scripts/                 下載 SAM-6D／權重、環境檢查
├─ windows/、linux/         安裝與啟動
├─ config/                  settings 範例
└─ tests/                   CPU 測試
```

## 測試

```powershell
<sam6d_python> -m unittest discover -s pipeline\tests -t pipeline
```

CPU 測試涵蓋輸入檢查、RLE 解碼、姿態一致性檢查、座標系換算、對稱誤差，以及每個樣本的 job 與真值。GitHub Actions 在每次 push 時執行，但不包含 GPU 推論；修改 SAM-6D 相關程式後，請在 GPU 電腦上跑 `Run_SAM6D.cmd --samples` 確認。

## 限制

- 一致性檢查分辨不出輪廓幾乎相同的翻轉（例如 `mustard_bottle`）。
- 對稱物的旋轉沒有唯一解。
- 模板只有代表色、沒有貼圖；場景有外觀相似的物體時，請提供 `target.box` 或 `target.mask`。
- 輸出是相機座標，沒有包含手臂基座標定。
- Linux 的 GPU 推論還沒有實機驗證。

更多細節見 [docs/TECHNICAL.md](docs/TECHNICAL.md)。
