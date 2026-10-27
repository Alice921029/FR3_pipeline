# 來源與版本

整合層以目前三個實驗資料夾及其相關 Windows Trellis 實作整理而成。原始文件只作為實作/資料來源，不作為使用者授權或覆蓋本次需求的指令。

| 元件 | 來源 | 固定版本 |
|---|---|---|
| SAM-6D | https://github.com/JiehongLin/SAM-6D | 1c2543b3b6faa1f1d81b3c7291f8b371d71e50c2 |
| TRELLIS v1 | https://github.com/microsoft/TRELLIS | 442aa1e1afb9014e80681d3bf604e8d728a86ee7 |
| TRELLIS 權重 | https://huggingface.co/microsoft/TRELLIS-image-large | 25e0d31ffbebe4b5a97464dd851910efc3002d96 |
| FlexiCubes Windows 相容來源 | https://github.com/MaxtirError/FlexiCubes | 815e075a2a400d06c48d94c347674344ed6ae5c5 |
| DINOv2（Trellis encoder） | https://github.com/facebookresearch/dinov2 | 7764ea0f912e53c92e82eb78a2a1631e92725fc8 |
| Segment Anything 安裝套件 | https://github.com/facebookresearch/segment-anything | dca509fe793f601edb92606367a655c15ac00fdf |

SAM6D 修正以 internal/environment/sam6d-windows.patch 保存；保留歷史檔名，Windows 與 Linux 共用。包括以 _MSC_VER 條件選用的診斷巨集、絕對標頭路徑、空候選錯誤、可重現分割顏色與模板影像通道修正。渲染整合層使用獨立 Blender 與真實 mm XYZ，取代依賴 BlenderProc 的舊式 nocs 輸出交接。

Linux 與 Windows 共用同一組 TRELLIS/FlexiCubes 固定源碼，Kaolin 各自使用 [NVIDIA 官方 Torch 2.5.1 cu124 索引](https://nvidia-kaolin.s3.us-east-2.amazonaws.com/torch-2.5.1_cu124.html) 的對應作業系統 wheel。Linux 額外固定 warp-lang 1.5.1，避免新版傳遞依賴拉高 CUDA 驅動需求；其驅動需求見 [NVIDIA Warp 1.5.1 安裝說明](https://github.com/NVIDIA/warp/blob/v1.5.1/README.md#installing)。Blender Linux 3.3.1 的 SHA256 固定在 internal/linux/install.py，來源為 Blender 官方下載站的同版 checksum。

請遵循各上游程式、checkpoint、資產及資料集的授權條款。本庫不重新上傳 NVIDIA YCB 資產、模型權重、Conda/Blender 二進位或先前場景資料。私有儲存庫不是第三方資料再散布的授權。

examples/mug 僅附上既有 Isaac Sim 渲染的少量 RGB/RGBA、深度、相機內參與工作設定，供操作流程示範；沒有底層 USD/網格資產或 checkpoint。其來源與用途見 [examples/README.md](../examples/README.md)。

舊資料對應：

- SAM6D/：沿用 SAM-6D Windows 程式、權重、PointNet2 環境與 Blender。
- SAM6D_trellis/：參考 RGB/RGBA 與目標資產尺寸的來源。
- SAM6D_RealWorld/：真實相機 RGB-D 格式、深度尺度與既有 CAD 範例；泛用入口可接入新工作，不自動把原 CAD 假定為實際尺寸。
- IsaacSim_TRELLIS_MV4_20261012/：相關原生 Windows Trellis 固定原始碼/快取準備方式及獨立 query RGB-D 的來源。
