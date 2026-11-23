"""Readable report.html for every run, including failed ones."""
from html import escape
import json
from pathlib import Path


def write_report(folder):
    folder = Path(folder)

    def read(name):
        path = folder / name
        return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}

    status, pose, model = read("run_status.json"), read("pose.json"), read("cad/model_info.json")
    evaluation = read("evaluation.json")
    complete = status.get("completed") is True
    title = "SAM-6D 完成：姿態通過 RGB-D 一致性檢查" if complete else "SAM-6D 未完成：請查看失敗原因"
    color = "#08764b" if complete else "#9b4b00"

    def row(key, value):
        return "<tr><th>" + escape(key) + "</th><td>" + escape(str(value)) + "</td></tr>"

    details = row("輸出資料夾", folder) + row("最後階段", status.get("current_stage", "unknown"))
    if status.get("error"):
        details += row("錯誤", status["error"])
    if model:
        details += row("CAD X / Y / Z 尺寸（mm）", " / ".join("%.2f" % v for v in model.get("extents_mm", [])))
        if model.get("texture_used"):
            details += row("模板外觀", "CAD 貼圖（%d×%d）" % tuple(model["texture_size"]))
        elif "texture_used" in model:
            details += row("模板外觀", "單一代表色 %s（%s）" % (model.get("template_color_rgb"), model.get("texture_not_used_reason")))
    for stage, seconds in status.get("timings_seconds", {}).items():
        details += row("時間：" + stage + "（秒）", seconds)
    if complete and pose:
        details += row("物體位置：相機 X / Y / Z（mm）", " / ".join("%.2f" % v for v in pose["t_mm"]))
        details += row("SAM-6D 分數（不是準確率）", "%.3f" % pose["score"])
        validation = pose["validation"]
        details += row("深度殘差中位數（mm）", "%.2f（上限 %.2f）" % (validation["median_depth_residual_mm"], validation["max_residual_mm"]))
        details += row("近似遮罩 IoU", "%.3f（下限 0.35）" % validation["mask_iou_approx"])
    if evaluation:
        details += row("與真值比較：平移誤差（mm）", evaluation["t_err_mm"])
        details += row("與真值比較：旋轉誤差（度）", evaluation["rot_err_deg"] if evaluation["rot_err_deg"] is not None else "球體，不計旋轉")
    preview = ""
    for name, label in (("pose_overlay.png", "選定姿態：CAD 包圍盒投影"), ("sam6d_results/vis_pem.png", "SAM-6D PEM 視覺化")):
        if complete and (folder / name).is_file():
            preview += "<h2>" + escape(label) + "</h2><img src=\"" + name + "\" alt=\"" + escape(label) + "\">"
    links = []
    for name, label in (("pose.json", "姿態 pose.json"), ("pose_validation.json", "所有候選的檢查"),
                        ("sam6d_results/detection_ism.json", "ISM 分割候選"), ("sam6d_results/detection_pem.json", "PEM 姿態候選"),
                        ("cad/model_mm.ply", "SAM-6D 使用的 CAD（mm，置中）"), ("cad/model_textured.obj", "模板用的貼圖 CAD（mm，置中）"), ("run_status.json", "執行紀錄")):
        if (folder / name).is_file():
            links.append("<li><a href=\"" + name + "\">" + escape(label) + "</a></li>")
    for path in sorted(folder.glob("*.log")):
        links.append("<li><a href=\"" + escape(path.name, quote=True) + "\">" + escape(path.name) + "</a></li>")
    body = ("<!doctype html><html lang=\"zh-Hant\"><meta charset=\"utf-8\"><title>SAM-6D 結果</title><style>"
            "body{max-width:1000px;margin:36px auto;padding:0 20px;font:16px/1.65 system-ui}h1{color:" + color + "}"
            "table{border-collapse:collapse;width:100%}th,td{padding:10px;border-bottom:1px solid #ddd;text-align:left;"
            "overflow-wrap:anywhere}th{width:280px}img{max-width:100%;margin:12px 0}.note{background:#f4f5f6;padding:16px}"
            "</style><h1>" + title + "</h1><table>" + details + "</table>" + preview +
            "<p class=\"note\">一致性檢查只表示姿態和觀測的 RGB-D 吻合，不代表真值精度。座標為 OpenCV 相機座標"
            "（X 右、Y 下、Z 前），尚未換算成機械手臂基座座標。</p><h2>檔案與日誌</h2><ul>" + "".join(links) + "</ul></html>")
    (folder / "report.html").write_text(body, encoding="utf-8")
