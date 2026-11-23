# SAM6D：已知 CAD ＋ 場景 RGB-D 

輸入**物體的 CAD 模型**和**一張場景 RGB-D**（RGB、對齊的原始深度、相機內參），<br>
用 [SAM-6D](https://github.com/JiehongLin/SAM-6D) 估計物體在相機座標下的 6D 姿態（旋轉 R、平移 t）。

![SAM-6D 架構流程：以棒球 CAD 與場景 RGB-D 估計 6D 姿態](docs/images/sam6d-baseball-workflow.png)

1. cad模型、場景RGB、深度資訊、相機參數 需要事先擁有
2. 因SAM6D的輸入要求毫米單位，需要事先轉換
3. SAM6D中的Blender會渲染出42個視角的樣板（CAD 有貼圖就用貼圖，沒有就用單一代表色）
4. 結合樣板與場景RGB、深度資訊、相機參數丟入SAM6D(ISM,PEM)
5. 根據預測出來的位姿估計與場景RGB計算深度殘差、表面殘差、投影遮罩 IoU，在通過的候選中選 SAM-6D 分數最高的作為輸出
6. 舊版紀錄已移入other



---

### Windows

1. 下載（Code → Download ZIP 後解壓縮，或 `git clone`）。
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

<br>
Linux 把 Run_SAM6D.cmd 換成 bash Run_SAM6D.sh，參數相同。

---

## 輸入格式

每個物體一個資料夾，內容和 [`samples/`](samples) 相同：

```text
my_object/
├─ job.json
├─ cad/object.obj          PLY／OBJ／STL／GLB 都可以；有貼圖時連同 .mtl 和圖檔一起放
└─ scene/
   ├─ rgb.png
   ├─ depth.png
   └─ camera.json
```

`job.json`（路徑相對於 job.json 所在的資料夾）：

```json
{
  "name": "my_object",
  "cad": {"path": "cad/object.obj", "units": "mm", "texture": "auto"},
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
| `cad.texture`（選用） | `auto`（預設）：優先用 CAD 的貼圖渲染模板，沒有貼圖才用代表色。`on`：一定要用貼圖，找不到就報錯（避免貼圖路徑錯了卻沒發現）。`off`：不用貼圖 |
| `template_color_rgb`（選用） | 只有 CAD 沒有貼圖（或 `cad.texture` 是 `off`）時才用的模板代表色，數值 0–1（sRGB）。填物體的主要顏色能明顯改善比對；預設是灰色 |

### CAD 貼圖

**pipeline 以有貼圖的 CAD 為主，請盡量提供有貼圖的 CAD。** <br>
預設（`cad.texture: auto`）會用 CAD 的貼圖渲染模板<br>
只有 CAD 沒有貼圖時，才改用 `template_color_rgb` 單一代表色。<br>
8 個樣本都附有貼圖 CAD。

貼圖模板和單色模板的其他渲染設定（光源、粗糙度、解析度）完全相同，只有顏色來源不同。

- 支援：
 1. OBJ＋MTL＋圖檔（MTL 的 `map_Kd`，圖檔放在 MTL 寫的相對位置）
 2. GLB／glTF 的 base color 貼圖
 3. 帶 UV 和貼圖的 PLY。
- 只用顏色貼圖；法線、粗糙度等其他貼圖會被忽略。只有頂點色的模型不算有貼圖，會改用 `template_color_rgb`。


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
| `cad/model_mm.ply` | SAM-6D 實際使用的 CAD（mm、置中，只有幾何） |
| `cad/model_textured.obj`、`.mtl`、`model_texture.png` | 模板渲染用的貼圖 CAD（同樣 mm、置中）；只有使用貼圖時才有 |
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

座標系是 OpenCV 相機座標（X 右、Y 下、Z 前），單位是公尺<br>
轉到世界／手臂座標要再乘上相機外參。

只有 PEM 候選通過 RGB-D 一致性檢查（深度殘差、表面殘差、投影 IoU），<br>
`run_status.json` 才會是 `completed: true`；<br>
否則流程停止，並在 `report.html` 寫出原因。

---

## 樣本

[`samples/`](samples) 有 8 個 Isaac Sim 場景，每個都附 CAD、RGB-D、內參、真值和先前的結果：
<br>

每個樣本約 40–60 秒：
1. 模板渲染約 12–18 秒（同一個 CAD 第二次執行會用快取）<br>
2. 分割約 25–32 秒<br>
3. 姿態約 7–15 秒


| 樣本 | 平移誤差 | 旋轉誤差 | 備註 |
|---|---|---|---|
| banana | 1.20 mm | 0.78° | |
| baseball | 1.51 mm | 不計 | 球體 |
| cookie_box | 2.39 mm | 1.00° | |
| mug | 0.79 mm | 2.67° | |
| mustard_bottle | 1.99 mm | 0.28° | |
| power_drill | 2.43 mm | 0.69° | |
| rubiks_cube | 1.45 mm | 0.17° | 計入立方體對稱 |
| soup_can | 1.61 mm | 1.25° | 只比較圓柱軸 |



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
- `pointnet2_backend`：`auto` 會先試編譯版的 pointnet2，載入失敗就改用 `pipeline/pointnet2_torch` 的純 PyTorch 版。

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

CPU 測試涵蓋輸入檢查、CAD 貼圖讀取與換算、RLE 解碼、姿態一致性檢查、座標系換算、對稱誤差，以及每個樣本的 job 與真值。

