# FR3_pipeline

將參考 RGB／RGBA、場景 RGB-D 與相機內參串成可自行執行的流程：

```mermaid
flowchart LR
    A[同一物件的 RGB / RGBA] --> B[TRELLIS v1]
    B --> C[三角網格]
    D[已知尺寸 / 目標 RGB-D] --> E[等比例尺度校正]
    C --> E
    E --> F[中心化 mm CAD + 42 視角模板]
    G[場景 RGB + 深度 + 內參] --> H[SAM-6D 分割及姿態]
    F --> H
    H --> I[目標篩選及 RGB-D 一致性檢查]
    I --> J[pose.json + 疊圖 + 執行報告]
```

不需要每次透過 Codex。日常入口是 **雙擊 `Run_Pipeline.cmd`**，或用同一份 JSON 重複執行。

## 操作

1. 選取同一物體的參考圖。建議先用一張清楚、完整的 RGBA；可選多張，原始 RGB 也支援去背。若畫面中有多個物體，提供對應 reference_masks。
2. 選取要辨識的場景 RGB、原始深度與 camera.json。參考圖和場景圖可來自不同拍攝位置。
3. 選尺度：填入已知尺寸（mm），或以 RGB-D 估計。RGB-D 模式必須在視窗框選目標，或給定目標遮罩；框選後以 SAM 產生遮罩。
4. 按「檢查輸入」，再按「執行完整流程」。可以先儲存設定，下次直接載入。
5. 用「開啟最近結果」檢查 `pose_overlay.png`、`pose.json`、`scale_report.json`。只有所有步驟與一致性檢查通過，`run_status.json` 才會是 completed=true。

第一次設定、同事安裝與共用方式見 [docs/SETUP.md](docs/SETUP.md)。資料規格與尺度細節見 [docs/INPUTS.md](docs/INPUTS.md)。實測範圍見 [docs/VALIDATION.md](docs/VALIDATION.md)。

## 命令列

複製 `job.example.json`，填入自己的路徑；工作路徑相對於 JSON 所在目錄：

```powershell
.\Launch.ps1 -Config .\my_object.local.json -Check
.\Launch.ps1 -Config .\my_object.local.json
```

也可直接使用 SAM6D Python：

```powershell
& '你的sam6d/python.exe' run_pipeline.py --config my_object.local.json
```

`--prepare-only` 只做生成與尺度校正；`--output` 可指定全新結果目錄。既有結果不覆蓋。`existing_mesh` 可使用先前生成的原始 PLY／GLB／OBJ 略過 Trellis；輸入網格仍依目前 scale 設定重新校正，不要把已是 mm 的模型再次當成未校正模型解讀。

這台電腦另可載入 `mug_demo.local.json`。示範資料複製到 data/mug_demo，來自既有模擬拍攝，原資料夾保留。它不會隨 Git 上傳。若要重新匯入：`python scripts/import_legacy.py`。

## 輸出

| 路徑 | 內容 |
|---|---|
| inputs/、input_manifest.json | 輸入快照、原始路徑與 SHA256 |
| generation/ | Trellis 原始網格、實際模型輸入、生成來源紀錄 |
| scale_report.json | 公尺/毫米關係、等比例係數、原點轉換、校正品質 |
| cad/model_mm.ply、model_m.glb | 中心化網格：SAM6D 用 PLY(mm)；GLB 依格式慣例以 m 儲存供預覽/交換 |
| templates/ | 42 組 RGB、單通道遮罩與帶正負號的局部 XYZ(mm) |
| sam6d_results/ | SAM6D 原始分割、候選姿態、可視化 |
| pose_validation.json | 每個候選與觀測深度、遮罩的一致性檢查 |
| pose.json、pose_overlay.png | 通過檢查後的選定姿態與包圍盒投影 |
| run_status.json、各階段.log | 完成狀態、時間、錯誤位置 |

`pose.json` 的 `t_mm` 為相機座標毫米；`T_camera_object_m` 為平移採公尺的 4×4 矩陣。座標是 OpenCV X右/Y下/Z前，模型原點為包圍盒中心。SAM6D 評分不是準確率百分比。

## 能力與限制

- Trellis 產生可供 SAM6D 使用的三角網格；不是 STEP／IGES 或參數化工程 CAD。
- RGB 無法單獨提供物理尺度。已知尺寸模式以指定模型軸或 longest 的包圍盒尺寸等比例縮放，必須對應實物的同一尺寸；不會用非等比例拉伸掩蓋形狀錯誤。
- depth_fit 聯合估計尺度與對齊，會拒絕深度/遮罩不一致的解。它是單視角部分表面的估計，遮擋、對稱性及生成形狀錯誤仍可導致偏差；一致性檢查不等同真值精度保證。
- 本版採用已在本機可執行的 mesh-only Trellis。模板使用代表色，不含 UV 貼圖；對標籤、紋理、細小構造與高度對稱物體，辨識品質可能不足。
- 多圖模式是多圖條件生成，不讀拍攝相機姿態，也不等同精確多視角重建。形狀不合時應改善生成結果，不能只改尺度。
- 目前完成離線建模與相機座標下的姿態輸出；尚未包含 FR3 基座/手眼校正、碰撞檢查或手臂控制。

## 原始碼管理

整合程式在 `fr3/`，模型安裝與下載在 `scripts/`，版本規格與 SAM6D Windows 修正在 `environment/`。大型影像、結果、權重、Conda 環境不進 Git。官方專案以固定版本取得，無需把三個舊資料夾整包搬進共用儲存庫。

```powershell
python -m unittest discover -s tests -v
```

上游：[Microsoft TRELLIS](https://github.com/microsoft/TRELLIS)、[SAM-6D](https://github.com/JiehongLin/SAM-6D)。版本與第三方來源見 [THIRD_PARTY.md](THIRD_PARTY.md)。
