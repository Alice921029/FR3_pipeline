# 輸入規格與尺度

## 參考影像

`reference_images`：1–16 張同一個物件的 RGB 或 RGBA。不同物件不能混在同一次生成。先試單張清晰 RGBA；多張物件外觀/視角若矛盾，生成可能變形。

`reference_masks`：選用，單通道 PNG、非零為目標，數量與參考圖一致且尺寸相同。視窗會依檔名排序配對，請使用相同編號。有遮罩時會先組成 RGBA，避免 RGB 自動去背選錯物體。遮罩只用於參考圖，不是 SAM6D 查詢畫面的遮罩。

## 查詢 RGB-D

- query.rgb：要估計物體姿態的場景 RGB。
- query.depth：原始 16-bit 單通道 PNG，或 2D 數值 NPY。無效深度為 0。PNG 深度預覽、偽彩色深度及截圖不能作為輸入。
- query.camera：`cam_K` 為 row-major 3×3 內參；`depth_scale` 為每個原始深度值代表的 **毫米**，不是公尺。
- 深度必須是沿相機光軸的 Z，而非到相機的射線距離。RGB 與深度必須完成像素對齊、去畸變；內參屬於對齊後的畫面。程式能檢查尺寸與數值，無法從檔案自動證明硬體已正確標定/對齊。
- NPY 若單位是 m，depth_scale=1000；PNG 若一格為 1 mm，depth_scale=1。進 SAM6D 前統一保存成 1 mm 單位 PNG，量化誤差最多約 0.5 mm；支援範圍 0–65535 mm。

```json
{
  "cam_K": [640.0, 0.0, 320.0, 0.0, 640.0, 240.0, 0.0, 0.0, 1.0],
  "depth_scale": 1.0
}
```

這只是格式範例，不能當成任意相機的真實內參。

## 尺度方式

### 已知尺寸

```json
"scale": {"method": "known_dimension", "axis": "z", "size_mm": 100.0}
```

此例假設生成模型的局部 Z 軸高度對應實物 100 mm。也可指定 x、y、longest。longest 是模型局部軸對齊包圍盒的最大邊，不是兩點最遠距離；若生成物體歪斜，應先選對軸或修正模型方向。整個網格只乘上一個係數，保持比例。

### RGB-D 估計

```json
"scale": {"method": "depth_fit"},
"query": {
  "rgb": "data/rgb.png", "depth": "data/depth.png", "camera": "data/camera.json",
  "mask": null, "target_box": [210, 130, 436, 346]
}
```

框座標為原始 RGB 像素 `[x1,y1,x2,y2]`；會以 SAM 產生目標遮罩。也可直接提供 mask。這些座標只是例子，應依畫面重選。

演算法把有效目標深度反投影為 mm 點雲，用 PCA 及 24 個 proper-axis 旋轉初始化，對可見模型表面做雙向修剪的 similarity ICP，估計單一尺度、旋轉及平移。檢查近似遮罩重疊、表面距離、深度殘差及尺度邊界。`alignment_R/t` 只用於尺度診斷；正式輸出的 R/t 仍由 SAM6D 計算。

預設要求目標內至少 150 個有效深度點、有效比例至少 50%；尺度擬合遮罩 IoU >=0.60，median 殘差需低於 max(5 mm, 目標點雲對角長度×4%)。`scale_bounds_mm_per_unit` 可設定經物理資訊支持的範圍；`max_residual_mm`、`min_mask_iou` 供工程調校，不應為了讓錯誤模型過關任意放寬。

單張深度通常看不到完整背面；對平面、薄物、強遮擋與旋轉對稱物，尺度/姿態可能欠約束。精密用途請用實際量測尺寸確認尺度。

## SAM6D 與輸出檢查

給定目標遮罩/框時，先剔除和目標遮罩 IoU <0.25 的 SAM6D proposal。PEM 對剩餘候選估計姿態，再以 RGB-D 檢查模型投影與深度。預設 near-surface/depth median 殘差 <=max(8 mm, CAD 對角長度×6%)、近似遮罩 IoU >=0.35。從通過的候選中選最高 SAM6D 分數。

沒有指定目標時，會對每個候選用自身分割遮罩檢查；存在外觀相似物件時仍可能混淆，建議框選目標。通過檢查表示與觀測大致一致，不代表精確真值或可直接控制手臂。
