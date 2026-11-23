# 樣本資料：已知 CAD + 場景 RGB-D

8 個物體，全部來自 Isaac Sim 5.1 的桌面場景（FR3_pipeline2「流程一」實驗，2026-11-22）。每個物體只拍一張固定相機的 RGB-D，沒有提供遮罩或框。

| 樣本 | CAD 尺寸 X×Y×Z（mm） | 對稱 | 先前結果：平移誤差 | 先前結果：旋轉誤差 | 備註 |
|---|---|---|---|---|---|
| `banana` | 197.2 × 38.5 × 74.1 | 無 | 1.54 mm | 0.54° | |
| `baseball` | 87.3 × 87.5 × 87.8 | 球體 | 1.07 mm | 不計 | 球體的旋轉無法觀測 |
| `cookie_box` | 163.7 × 213.4 × 73.0 | 無 | 2.29 mm | 0.96° | |
| `mug` | 88.8 × 127.6 × 110.1 | 無 | 0.99 mm | 1.29° | |
| `mustard_bottle` | 96.0 × 191.3 × 58.3 | 無 | 1.36 mm | **179.91°** | **已知失敗**：瓶子躺著，SAM-6D 把它估成上下顛倒（輪廓幾乎一樣，只有瓶嘴方向相反），一致性檢查仍然通過 |
| `power_drill` | 184.4 × 187.1 × 57.7 | 無 | 2.55 mm | 0.72° | |
| `rubiks_cube` | 72.2 × 72.2 × 72.3 | 立方體 | 1.46 mm | 0.24° | 不計對稱時是 89.96°（轉 90° 外觀相同） |
| `soup_can` | 67.9 × 103.1 × 68.7 | 圓柱（Y 軸） | 2.96 mm | 1.68° | 只比較圓柱軸方向；不計對稱時是 178.37° |

「先前結果」是 2026-11-22 在 RTX 4060 Ti 16GB 上的實際結果，存在各樣本的 `reference_result/`。2026-11-23 用本儲存庫重跑全部樣本，8/8 完成，差異在 0.4 mm、0.8° 以內（數字見 [README](../README.md#樣本)）。

## 每個樣本的內容

```text
<樣本>/
├─ job.json                     pipeline 的輸入設定（相對路徑）
├─ cad/
│  ├─ object_cad_mm.ply         CAD（毫米，原點在包圍盒中心，Z 朝上）
│  └─ cad_info.json             尺寸、來源資產、模板代表色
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

照同樣的結構建立資料夾即可，`evaluation/` 和 `reference_result/` 可以省略。規格見 [README 的輸入說明](../README.md#輸入格式)。

CAD 來自 NVIDIA Isaac Sim 資產（YCB 物體與 Isaac Props），只供本專案測試，重新散布前請確認原始資產的授權條款。
