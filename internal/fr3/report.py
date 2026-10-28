"""Write a readable local report for non-programmers, including failed runs."""
from html import escape
import json
from pathlib import Path


def write_report(folder):
    folder = Path(folder)
    def read(name):
        path = folder / name
        return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}
    status, scale, pose = read('run_status.json'), read('scale_report.json'), read('pose.json')
    complete = status.get('completed') is True
    title = '流程完成：已通過觀測一致性檢查' if complete else ('模型準備完成：未執行姿態估計' if status.get('prepared') else '流程未完成：請檢查以下原因')
    color = '#08764b' if complete else '#9b4b00'
    def row(key, value):
        return '<tr><th>' + escape(key) + '</th><td>' + escape(str(value)) + '</td></tr>'
    details = row('工作目錄', folder) + row('最後階段', status.get('current_stage', 'unknown'))
    automatic = read('auto_target/selection.json')
    if automatic:
        details += row('目標選擇', 'SAM6D 自動分割與外觀比對＋深度尺度檢查')
        details += row('目標比對分數（不是成功率）', '%.3f' % automatic['match_score'])
    if status.get('error'):
        details += row('錯誤', status['error'])
    if scale:
        details += row('尺度方式', 'RGB-D 估計' if scale.get('method') == 'depth_fit' else '已知尺寸')
        details += row('模型 X / Y / Z 尺寸（mm）', ' / '.join('%.2f' % v for v in scale.get('model_extents_mm', [])))
        details += row('尺度檢查', scale.get('quality'))
    if complete and pose:
        details += row('物體位置：相機 X / Y / Z（mm）', ' / '.join('%.2f' % v for v in pose['t_mm']))
        details += row('SAM6D 分數（不是準確率）', '%.3f' % pose['score'])
        details += row('近似遮罩重疊 IoU', '%.3f' % pose['validation']['mask_iou_approx'])
    preview = '<img src="pose_overlay.png" alt="模型包圍盒投影到 RGB">' if complete and (folder / 'pose_overlay.png').exists() else ''
    if (folder/'auto_target/selected_target.png').is_file():
        preview = '<h2>自動選定的物件（綠色區域）</h2><img src="auto_target/selected_target.png" alt="自動選定目標">' + preview
    links = []
    for name, label in [('cad/model_m.glb', '模型 GLB（公尺）'), ('cad/model_mm.ply', '模型 PLY（毫米）'), ('pose.json', '姿態資料'),
                        ('scale_report.json', '尺度細節'), ('pose_validation.json', '候選檢查'), ('run_status.json', '執行紀錄')]:
        if (folder / name).is_file():
            links.append('<li><a href="' + name + '">' + label + '</a></li>')
    for path in sorted(folder.glob('*.log')):
        links.append('<li><a href="' + escape(path.name, quote=True) + '">' + escape(path.name) + '</a></li>')
    for path in ('auto_target/candidates.json', 'auto_target/scale_candidates.json', 'auto_target/selection.json', 'auto_target/candidates_overlay.png'):
        if (folder/path).is_file():
            links.append('<li><a href="' + path + '">' + path + '</a></li>')
    body = '<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>FR3_pipeline 結果</title><style>body{max-width:1000px;margin:36px auto;padding:0 20px;font:16px/1.65 system-ui}h1{color:' + color + '}table{border-collapse:collapse;width:100%}th,td{padding:10px;border-bottom:1px solid #ddd;text-align:left;overflow-wrap:anywhere}th{width:240px}img{max-width:100%;margin:20px 0}.note{background:#f4f5f6;padding:16px}</style><h1>' + title + '</h1><table>' + details + '</table>' + preview + '<p class="note">RGB-D 尺度與姿態檢查是觀測一致性指標，不代表真值精度。需要準確尺寸時，請使用實際量測值。座標為相機 X右、Y下、Z前；尚未換算成機械手臂基座座標。</p><h2>檔案與日誌</h2><ul>' + ''.join(links) + '</ul></html>'
    (folder / 'report.html').write_text(body, encoding='utf-8')
