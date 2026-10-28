"""User-facing job preparation; settings stay in files, never in edited source code."""
import json
from pathlib import Path
import re

IMAGE_SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp'}


def discover_folder(folder):
    root = Path(folder).resolve()
    query = root / 'query' if (root / 'query').is_dir() else root
    required = {key: query / name for key, name in [('rgb', 'rgb.png'), ('camera', 'camera.json')]}
    depth = next((query / name for name in ('depth.png', 'depth.npy') if (query / name).is_file()), None)
    missing = [path.name for path in required.values() if not path.is_file()]
    if depth is None:
        missing.append('depth.png 或 depth.npy')
    if missing:
        raise ValueError('資料夾缺少：' + '、'.join(missing) + '。請參考 docs/QUICKSTART.md 的資料夾格式。')
    refs = sorted(p for p in (root / 'reference').glob('*') if p.suffix.lower() in IMAGE_SUFFIXES)
    if not refs and (root/'reference.png').is_file():
        refs = [root/'reference.png']
    masks = sorted(p for p in (root / 'reference_masks').glob('*.png'))
    if masks and len(masks) != len(refs):
        raise ValueError('reference_masks 的數量必須與 reference 影像一致，並以相同編號配對。')
    name = re.sub(r'[^A-Za-z0-9_-]', '_', root.name).strip('_')[:70] or 'my_object'
    return {'name': name, 'reference_images': [str(p) for p in refs],
            'reference_masks': [str(p) for p in masks], 'existing_mesh': None,
            'query': {**{key: str(path) for key, path in required.items()}, 'depth': str(depth),
                      'mask': str(query / 'mask.png') if (query / 'mask.png').is_file() else None, 'target_box': None},
            'scale': {'method': 'depth_fit'}, 'trellis': {'seed': 42, 'steps': max(12, len(refs))}}


def make_job(fields, refs, masks, target_box):
    scale = {'method': fields['method']}
    if scale['method'] == 'known_dimension':
        try:
            value = float(fields['size_mm'])
        except (ValueError, TypeError):
            raise ValueError('請填入實際量測尺寸（mm）；不知道尺寸時請選 RGB-D 估計。') from None
        if not 0 < value < float('inf'):
            raise ValueError('實際尺寸必須是大於 0 的有限數值（mm）。')
        scale.update(axis=fields['axis'], size_mm=value)
    return {'name': fields['name'].strip(),
            'reference_images': sorted(refs) or ([fields['rgb']] if not fields['existing_mesh'] and fields['rgb'] else []),
            'reference_masks': sorted(masks), 'existing_mesh': fields['existing_mesh'] or None,
            'query': {**{key: fields[key] or None for key in ('rgb', 'depth', 'camera', 'mask')}, 'target_box': target_box},
            'scale': scale, 'trellis': {'seed': 42, 'steps': max(12, len(refs))}}


def camera_info(fx, fy, cx, cy, depth_scale, width, height):
    import math
    try:
        values = [float(v) for v in (fx, fy, cx, cy, depth_scale)]
    except (ValueError, TypeError):
        raise ValueError('fx、fy、cx、cy 與深度比例都需要填入數值。') from None
    if not all(math.isfinite(v) for v in values):
        raise ValueError('相機參數必須是有限數值。')
    fx, fy, cx, cy, depth_scale = values
    if fx <= 0 or fy <= 0 or depth_scale <= 0 or not 0 <= cx < width or not 0 <= cy < height:
        raise ValueError('fx、fy、深度比例需大於 0；cx、cy 必須位於 RGB 畫面內。')
    return {'cam_K': [fx, 0., cx, 0., fy, cy, 0., 0., 1.], 'depth_scale': depth_scale}


def isolate_shared_reference(job, query_rgb, mask_path, output):
    """Use the selected target mask when the reference is the same query RGB."""
    from PIL import Image
    from .io import sha256
    if job.get('reference_masks') or not mask_path:
        return []
    query_hash = sha256(query_rgb)
    derived = []
    for index, reference in enumerate(job.get('reference_images', [])):
        if sha256(reference) == query_hash:
            with Image.open(reference) as source, Image.open(mask_path) as mask:
                rgba = source.convert('RGBA')
                rgba.putalpha(mask.convert('L'))
            path = Path(output) / ('reference_target_%02d.png' % index)
            rgba.save(path)
            job['reference_images'][index] = str(path)
            derived.append({'reference_index': index, 'path': str(path), 'mask_sha256': sha256(mask_path)})
    return derived
