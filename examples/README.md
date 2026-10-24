# 模擬範例

`mug/job.json` 使用專案隨附的相對路徑，不需要桌面上的舊實驗資料。

- reference.png：建模用的馬克杯 RGBA。
- rgb.png、depth.png、camera.json：另一個視角的對齊 RGB-D，深度為 1 mm/格。
- 目標框與資料來源：2026-10-19 既有 Isaac Sim 拍攝；與 docs/VALIDATION.md 的完整流程驗證使用相同資料。

影像為模擬渲染，並非實機精度測試。本範例不包含底層 NVIDIA/YCB 資產或真值姿態，也不把真值遮罩用於推論選答案。生成結果會因模型/GPU數值差異改變；尺度仍需依實際需求驗證。
