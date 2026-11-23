# 樣本資料：已知 CAD + 場景 RGB-D

8 個物體，全部來自 Isaac Sim 5.1 的桌面場景（FR3_pipeline2「流程一」實驗，2026-11-22）。每個物體只拍一張固定相機的 RGB-D，沒有提供遮罩或框。

| 樣本 | CAD 尺寸 X×Y×Z（mm） | 對稱 | 平移誤差 | 旋轉誤差 | 備註 |
|---|---|---|---|---|---|
| `banana` | 197.2 × 38.7 × 74.1 | 無 | 1.20 mm | 0.78° | |
| `baseball` | 87.1 × 87.1 × 87.1 | 球體 | 1.51 mm | 不計 | 球體的旋轉無法觀測 |
| `cookie_box` | 164.0 × 213.4 × 71.8 | 無 | 2.39 mm | 1.00° | |
| `mug` | 88.8 × 127.6 × 110.1 | 無 | 0.79 mm | 2.67° | |
| `mustard_bottle` | 96.0 × 191.3 × 58.3 | 無 | 1.99 mm | 0.28° | 單色模板時常繞瓶身長軸翻面 180°（2026-11-22 是 179.91°），一致性檢查擋不掉；改用貼圖後 6/6 次正確 |
| `power_drill` | 184.4 × 186.8 × 57.2 | 無 | 2.43 mm | 0.69° | |
| `rubiks_cube` | 72.1 × 72.1 × 72.1 | 立方體 | 1.45 mm | 0.17° | 不計對稱時，轉 90° 外觀相同 |
| `soup_can` | 67.7 × 101.9 × 67.7 | 圓柱（Y 軸） | 1.61 mm | 1.25° | 只比較圓柱軸方向 |

誤差是 2026-11-23 用貼圖 CAD 在 RTX 4060 Ti 16GB 上的實際結果，存在各樣本的 `reference_result/`。8/8 完成。

### 2026-11-23：CAD 換成有貼圖的版本

- 8 個樣本的 CAD 都改成從原始 Isaac 資產直接匯出的**可見網格＋顏色貼圖**（`object_cad_mm.obj`）。舊的 `object_cad_mm.ply` 是從 Isaac 匯出的真值網格，多包含了隱藏的網格，所以有些物體尺寸稍大（例如 `cookie_box` 的 Z 是 73.0 mm，實際看得到的盒子是 71.8 mm）。新 CAD 的尺寸和 Isaac 記錄的物體範圍一致。
- 真值重新換算到新 CAD 的座標系：用 Isaac 匯出時記錄的物體姿態，把新、舊 CAD 對應起來（兩者的頂點完全重合，誤差 0.000 mm），再乘到原本的真值上。場景和相機都沒有改變。
- 換算後用場景深度驗證：新 CAD 在新真值下的深度殘差和舊 CAD 相同或更小。

## 每個樣本的內容

```text
<樣本>/
├─ job.json                     pipeline 的輸入設定（相對路徑）
├─ cad/
│  ├─ object_cad_mm.obj         有貼圖的 CAD（毫米，原點在包圍盒中心，資產原本的軸向）
│  ├─ object_cad_mm.mtl         材質，指向 object_texture.jpg
│  ├─ object_texture.jpg        顏色貼圖（原始資產 2048²／4096²，縮成 1024²）
│  └─ cad_info.json             尺寸、來源資產、模板代表色（只在不用貼圖時使用）
├─ scene/
│  ├─ rgb.png                   場景 RGB，640×480
│  ├─ depth.png                 原始深度，uint16，1 格 = 1 mm，0 = 無效
│  ├─ camera.json               cam_K（fx=fy≈497.8, cx=320, cy=240）、depth_scale=1.0
│  └─ extrinsics.json           相機到世界座標（T_world_camera_opencv_m）；SAM-6D 不使用，給下游換算世界座標
├─ evaluation/
│  └─ ground_truth.json         模擬器真值：T_camera_cad_m、T_world_cad_m、對稱類型。只用來評估，不能當輸入
└─ reference_result/            先前的 SAM-6D 結果：pose.json、pose_overlay.png、pose_validation.json、evaluation.json
```

## 換成自己的資料

照同樣的結構建立資料夾即可，`evaluation/` 和 `reference_result/` 可以省略。CAD 請盡量用有貼圖的格式（OBJ＋MTL＋圖檔，或 GLB）；沒有貼圖也能跑，但會改用單一代表色，容易把外形相近的方向估錯。規格見 [README 的輸入說明](../README.md#輸入格式)。

CAD 來自 NVIDIA Isaac Sim 資產（YCB 物體與 Isaac Props），只供本專案測試，重新散布前請確認原始資產的授權條款。
