# 技術細節：SAM-6D 的包裝方式

給要修改或接手這個 pipeline 的人看。一般使用方式見 [README](../README.md)。

## 1. 執行階段

`pipeline/run_sam6d.py` 依序執行下列階段。每個模型階段都是獨立子程序，log 寫在 `<輸出>/<stage>.log`，狀態寫在 `run_status.json`。

| stage | 執行環境 | 程式 | 做什麼 | 輸出 |
|---|---|---|---|---|
| `inputs` | 主程式 | `run_sam6d.py` | 複製輸入並記錄 sha256；深度換成 1 mm/格的 uint16；CAD 換成 mm 並移到包圍盒中心（`fr3/cad.py`）；CAD 有貼圖時另外寫出同座標的貼圖 OBJ | `inputs/`、`query/`、`cad/model_mm.ply`、（有貼圖時）`cad/model_textured.obj` |
| `target_mask`（選用） | SAM-6D | `sam_worker.py --mode mask` | 用 `target.box` 提示 SAM ViT-H 產生目標遮罩 | `query/target_mask.png` |
| `templates` | Blender 3.3.1 | `fr3/render_templates.py` | 用 SAM-6D 的 42 個視角（`cam_poses_level0.npy`）渲染 `rgb_i.png`、`mask_i.png`、`xyz_i.npy`（mm） | `templates/`（快取在 `cache/templates/`） |
| `segment` | SAM-6D | `sam_worker.py --mode segment` → 上游 ISM `run_inference_custom.py` | SAM 分割＋模板比對 | `sam6d_results/detection_ism.json` |
| （主程式） | 主程式 | `fr3/results.py: restrict_target` | 有給目標時，只保留和目標遮罩 IoU ≥ 0.25 的 ISM 候選 | `detection_ism.json`（過濾後）、`detection_ism_all.json` |
| `pose` | SAM-6D | `sam_worker.py --mode pose` → 上游 PEM `run_inference_custom.py` | 每批 `pem_batch_size` 個候選估計姿態 | `sam6d_results/detection_pem.json` |
| `validate` | 主程式 | `fr3/results.py: summarize` | 檢查姿態合法性與 RGB-D 一致性，在通過的候選中選 SAM-6D 分數最高的 | `pose.json`、`pose_validation.json`、`pose_overlay.png` |
| （結束時） | 主程式 | `fr3/report.py` | 成功或失敗都會產生 | `report.html` |

模板渲染器是本專案自己的 `render_templates.py`（Blender bpy，Cycles 16 spp，512×512），**不是**上游的 BlenderProc `Render/render_custom_templates.py`。有貼圖時匯入 `cad/model_textured.obj`（`axis_forward=Y, axis_up=Z`，座標不轉換），用它的顏色貼圖當 Base Color；沒有貼圖時匯入 `cad/model_mm.ply`，Base Color 是 `template_color_rgb`。兩種情況的粗糙度（0.65）、Metallic（0）、Specular（0.5）、光源和相機都一樣；貼圖的 alpha、法線、粗糙度連結會被拿掉。`templates.py` 會比對 Blender 匯入後的包圍盒和 `cad/model_mm.ply`（容許 0.05 mm），座標系不一致就停止。

快取的鍵值包含 CAD、渲染程式、視角檔、外觀（貼圖 OBJ／MTL／圖檔，或代表色）和 Blender 執行檔的 sha256，任何一項改變都會重新渲染。

## 2. 與 SAM-6D 之間的檔案介面

| 檔案 | 格式 |
|---|---|
| `query/rgb.png` | RGB uint8 |
| `query/depth.png` | uint16，**1 格 = 1 mm**，0 = 無效 |
| `query/camera.json` | `{"cam_K": [9 個值，row-major], "depth_scale": 1.0}` |
| `cad/model_mm.ply` | mm，原點 = 輸入 CAD 的包圍盒中心，軸向和輸入 CAD 相同；只有幾何（PEM 和一致性檢查用） |
| `cad/model_textured.obj`／`.mtl`／`model_texture.png` | 和 `model_mm.ply` 相同的頂點與面，加上 UV 和 RGB 貼圖（已乘上材質的顏色係數）；只給模板渲染用 |
| `templates/` | 42 組 `rgb_i.png`、`mask_i.png`、`xyz_i.npy`，以及 `render_info.json`、`template_manifest.json` |
| `sam6d_results/detection_ism.json` | ISM 候選；`segmentation` 是 COCO RLE |
| `sam6d_results/detection_pem.json` | PEM 候選；`R`（3×3）、`t`（mm）、`score` |

## 3. `pose.json`

| 欄位 | 說明 |
|---|---|
| `R`、`t_mm` | `p_camera_mm = R @ p_model_mm + t_mm`，model = `cad/model_mm.ply`（置中） |
| `T_camera_object_m` | 同上，4×4，平移單位公尺 |
| `T_camera_cad_m` | 相對於**輸入 CAD 原本座標系**的 4×4（公尺）；CAD 原本就置中時和上一個相同 |
| `cad_center_offset_mm` | 輸入 CAD 的包圍盒中心（mm） |
| `score` | SAM-6D 分數，**不是機率** |
| `validation` | 選定候選的殘差與 IoU |
| `robot_base_calibrated` | 永遠是 `false`：輸出是相機座標；轉成世界座標要乘上外參，例如 `T_world_camera_opencv_m @ T_camera_cad_m` |

座標系是 OpenCV 相機座標：X 右、Y 下、Z 前。

## 4. 對上游 SAM-6D 的修改

上游固定在 `JiehongLin/SAM-6D` commit `1c2543b3b6faa1f1d81b3c7291f8b371d71e50c2`，由 `pipeline/scripts/fetch_sam6d.py` 下載並套用：

| patch | 內容 |
|---|---|
| `sam6d-windows.patch` | pointnet2 用 MSVC 也能編譯（`__FUNCSIG__`、include 改絕對路徑）；ISM／PEM 沒有任何偵測時清楚報錯；ISM 移除 `distinctipy`；渲染程式可指定顏色 |
| `sam6d-single-proposal.patch` | ISM `detector.py` 的 `squeeze_()` 在只剩 1 個分割候選時會把 N 維也壓掉，出現 `not enough values to unpack (expected 3, got 2)`；小物體最常遇到 |

已經安裝好的 SAM-6D 可以補上缺少的 patch（已套用的會跳過）：

```text
<sam6d_python> pipeline/scripts/fetch_sam6d.py --patch-existing <SAM-6D 儲存庫>
```

`<SAM-6D 儲存庫>` 是 `sam6d_root` 往上一層的資料夾，也就是 git 儲存庫的根目錄。

執行時的修改（`fr3/sam_worker.py`，不修改上游檔案）：

- PEM 的 `Net.forward` 分批執行，每批 `pem_batch_size` 個候選，避免 GPU 記憶體不足；固定 `np.random.seed(42)`。
- **pointnet2 後端**（設定 `pointnet2_backend`）：
  - `compiled`：用 `pip install` 編譯的 CUDA 擴充。
  - `torch`：用 `pipeline/pointnet2_torch/` 的純 PyTorch 版。和 CUDA 版語意相同；舊資料比對平移差 0.03 mm、旋轉差 0°。
  - `auto`（預設）：能載入編譯版就用編譯版，否則改用 PyTorch 版。Windows 的「智慧型應用程式控制」會封鎖本機編譯、沒有簽章的 `_ext.pyd`（錯誤訊息：「應用程式控制原則已封鎖此檔案」），這時會自動改用 PyTorch 版。

## 5. 寫在程式裡的門檻

| 位置 | 條件 |
|---|---|
| `fr3/io.py: load_query` | 深度必須是 16-bit PNG 或數值 NPY，尺寸和 RGB 相同；`cam_K` 是沒有 skew 的針孔模型；畸變係數必須是 0 |
| `fr3/job.py: resolve_job` | CAD 換算成 mm 後，最大邊在 5–2000 mm 之間（用來抓錯 `cad.units`） |
| `fr3/templates.py` | 42 組模板齊全、沒有被裁切、xyz 在 CAD 包圍盒內、p99 重投影誤差 ≤ 1.5 px |
| `fr3/results.py: restrict_target` | ISM 候選和目標遮罩 IoU ≥ 0.25 |
| `fr3/results.py: summarize` | R 正交且 det = 1、t_z > 0；表面殘差和深度殘差中位數都 ≤ max(8 mm, CAD 對角線 × 6%)；投影遮罩 IoU ≥ 0.35 |

只有全部通過，`run_status.json` 才會是 `completed: true`。

## 6. 已知限制

- 一致性檢查只看「CAD 放在這個姿態時，和觀測到的深度吻不吻合」，**分辨不出輪廓幾乎相同的翻轉**。例如 `mustard_bottle` 用單色模板時常常繞長軸翻面 180°，仍然通過檢查；用貼圖模板才能分辨。所以 pipeline 以有貼圖的 CAD 為主，8 個樣本也都附貼圖。
- 對稱物（球、圓柱、立方體）的旋轉沒有唯一解；`evaluate.py` 會依 `symmetry` 計算誤差，pipeline 本身不處理對稱。
- CAD 沒有貼圖時，模板只有單一代表色；外觀相似的物體可能互相混淆，這時請給 `target.box` 或 `target.mask`。貼圖只用顏色，不支援頂點色、法線或粗糙度貼圖。
- 只有 RGB 不能執行；SAM-6D 的 PEM 需要深度點雲。
- GitHub Actions 只跑 CPU 測試，沒有測 GPU 推論。目前的 GPU 驗證平台是 Windows 11 + RTX 4060 Ti 16GB；Linux 還沒有實機跑過 GPU。

## 7. 程式對照

| 檔案 | 用途 |
|---|---|
| `pipeline/run_sam6d.py` | 主程式（單一 job） |
| `pipeline/run_samples.py` | 跑所有 `samples/*/job.json` 並和真值比較 |
| `pipeline/evaluate.py` | 用 `ground_truth.json` 評估單一 run |
| `pipeline/fr3/job.py` | job 與 settings 的驗證（CPU） |
| `pipeline/fr3/io.py` | 讀 RGB／深度／內參／遮罩／mesh |
| `pipeline/fr3/cad.py` | CAD 換算、置中、偵測並輸出貼圖 |
| `pipeline/fr3/sam_worker.py` | 在 SAM-6D 環境中執行 mask／segment／pose |
| `pipeline/fr3/render_templates.py` | Blender 模板渲染 |
| `pipeline/fr3/templates.py` | 模板檢查 |
| `pipeline/fr3/results.py` | ISM 過濾、姿態一致性檢查、`pose.json` |
| `pipeline/fr3/geometry.py` | z-buffer 可見點 |
| `pipeline/fr3/evaluation.py` | 和真值比較（含對稱） |
| `pipeline/fr3/report.py` | `report.html` |
| `pipeline/fr3/runtime.py` | 隔離的 Conda 環境變數 |
| `pipeline/pointnet2_torch/` | 純 PyTorch 版 pointnet2 |
| `pipeline/environment/` | 套件版本、patch、權重 sha256 |
| `pipeline/scripts/` | 下載 SAM-6D 與權重、環境檢查 |
| `pipeline/windows/`、`pipeline/linux/` | 安裝與啟動 |
| `pipeline/tests/` | CPU 測試 |
