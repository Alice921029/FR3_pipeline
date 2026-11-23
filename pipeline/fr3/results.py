import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_dilation, binary_erosion
from scipy.spatial import cKDTree

from .io import read_json, write_json, backproject
from .geometry import visible_points


def decode_rle(segmentation):
    if isinstance(segmentation['counts'], list):
        counts = segmentation['counts']
        flat = np.zeros(int(np.prod(segmentation['size'])), dtype=bool)
        cursor, value = 0, False
        for length in counts:
            if length < 0 or cursor + length > len(flat):
                raise ValueError('Invalid segmentation RLE')
            flat[cursor:cursor+length] = value
            cursor += length
            value = not value
        if cursor != len(flat):
            raise ValueError('Incomplete segmentation RLE')
        return flat.reshape(segmentation['size'], order='F')
    from pycocotools import mask as coco
    return coco.decode(segmentation) > 0


def restrict_target(out, target):
    path = out / 'sam6d_results/detection_ism.json'
    candidates = read_json(path)
    ranked = []
    for det in candidates:
        mask = decode_rle(det['segmentation'])
        iou = float((mask & target).sum() / max(1, (mask | target).sum()))
        ranked.append((iou, det))
    write_json(out / 'sam6d_results/target_filter.json', {'candidate_ious': [v[0] for v in ranked], 'min_iou': 0.25})
    selected = [det for iou, det in ranked if iou >= 0.25]
    if not selected:
        raise ValueError('No SAM-6D proposal overlaps the specified target. Inspect segmentation and CAD appearance.')
    write_json(out / 'sam6d_results/detection_ism_all.json', candidates)
    write_json(path, selected)


def pose_quality(det, mesh, samples, normals, depth, K, target):
    R, t = np.asarray(det['R']), np.asarray(det['t'])
    mask = target if target is not None else decode_rle(det['segmentation'])
    observed = backproject(depth, K, binary_erosion(mask, iterations=1))
    if len(observed) < 64:
        return {'accepted': False, 'reason': 'Insufficient valid target depth'}
    observed = observed[::max(1, len(observed)//3000)]
    points = samples @ R.T + t
    facing = np.einsum('ij,ij->i', normals @ R.T, points) < 0
    vi, uv = visible_points(points[facing], K, depth.shape, stride=2)
    visible = points[facing][vi]
    if len(visible) < 64:
        return {'accepted': False, 'reason': 'Insufficient projected CAD surface'}
    distances, _ = cKDTree(points).query(observed)
    residual = float(np.median(distances))
    projected_mask = np.zeros(depth.shape, dtype=bool)
    projected_mask[uv[:,1], uv[:,0]] = True
    projected_mask = binary_dilation(projected_mask, iterations=2)
    iou = float((projected_mask & mask).sum()/max(1,(projected_mask | mask).sum()))
    valid = mask[uv[:,1],uv[:,0]] & (depth[uv[:,1],uv[:,0]] > 0)
    depth_residual = float(np.median(np.abs(visible[valid,2]-depth[uv[valid,1],uv[valid,0]]))) if valid.any() else 1e9
    limit = max(8., float(np.linalg.norm(mesh.extents))*0.06)
    return {'accepted': bool(residual <= limit and depth_residual <= limit and iou >= 0.35),
            'median_surface_residual_mm': residual, 'median_depth_residual_mm':depth_residual,
            'mask_iou_approx':iou, 'max_residual_mm':limit,
            'meaning':'Consistency with observed RGB-D, not ground-truth pose accuracy'}


def summarize(out, K, mesh, depth, target=None, cad_center_mm=None):
    detections = read_json(out / "sam6d_results/detection_pem.json")
    if not detections:
        raise ValueError("SAM-6D returned no pose candidates")
    valid = []
    for det in detections:
        R, t = np.asarray(det["R"], dtype=float), np.asarray(det["t"], dtype=float).reshape(3)
        score = float(det["score"])
        if R.shape != (3, 3) or not np.isfinite(R).all() or not np.isfinite(t).all() or not np.isfinite(score) or t[2] <= 0:
            continue
        if not np.allclose(R.T @ R, np.eye(3), atol=1e-3) or abs(np.linalg.det(R) - 1) > 1e-3:
            continue
        valid.append(det)
    if not valid:
        raise ValueError("SAM-6D returned no finite, proper pose in front of the camera")
    from trimesh.sample import sample_surface
    samples, ids = sample_surface(mesh, 35000, seed=42)
    normals = np.asarray(mesh.face_normals)[ids]
    quality = [pose_quality(d, mesh, samples, normals, depth, K, target) for d in valid]
    write_json(out / 'pose_validation.json', {'candidates':[{'score':d['score'], **q} for d,q in zip(valid, quality)],
        'target_constrained':target is not None, 'ground_truth_used':False})
    eligible = [(d,q) for d,q in zip(valid, quality) if q['accepted']]
    if not eligible:
        raise ValueError('No SAM-6D pose passed RGB-D consistency checks. See pose_validation.json; improve model, scale or target selection.')
    det, selected_quality = max(eligible, key=lambda pair: pair[0]['score'])
    R, t = np.asarray(det["R"]), np.asarray(det["t"])
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = R, t / 1000
    report = {"score": float(det["score"]), "score_is_probability": False, "R": R.tolist(),
              "t_mm": t.tolist(), "T_camera_object_m": T.tolist(),
              "coordinate_frame": "OpenCV camera: X right, Y down, Z forward; centered CAD frame",
              "formula": "p_camera_mm = R @ p_model_mm + t_mm",
              "candidate_count": len(valid), "selection": "Highest SAM-6D score among poses passing RGB-D consistency checks",
              "validation":selected_quality, "target_constrained":target is not None,
              "robot_base_calibrated": False}
    # SAM-6D's model frame is the input CAD (in mm) shifted so that its bounding-box center is the origin.
    # Also report the pose of the CAD's own original frame: p_camera = R @ (p_cad - c) + t.
    center = np.zeros(3) if cad_center_mm is None else np.asarray(cad_center_mm, dtype=float)
    T_cad = T.copy()
    T_cad[:3, 3] = (t - R @ center) / 1000
    report.update(cad_center_offset_mm=center.tolist(), T_camera_cad_m=T_cad.tolist(),
                  frames="T_camera_object_m: centered cad/model_mm.ply; T_camera_cad_m: original input CAD frame")
    write_json(out / "pose.json", report)
    with Image.open(out / "query/rgb.png") as source:
        image = source.convert("RGB")
    draw = ImageDraw.Draw(image)
    corners = mesh.bounding_box.vertices
    points = corners @ R.T + t
    if (points[:, 2] > 0).all():
        p = points @ K.T
        uv = p[:, :2] / p[:, 2:]
        # Trimesh bounding-box edges preserve the correspondence to its own vertices.
        for a, b in mesh.bounding_box.edges_unique:
            draw.line([tuple(uv[a]), tuple(uv[b])], fill=(30, 230, 80), width=2)
    draw.text((10, 10), "SAM-6D score %.3f | t(mm) %.1f %.1f %.1f" % (det["score"], *t), fill="yellow")
    image.save(out / "pose_overlay.png")
