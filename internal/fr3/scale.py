"""Uniform metric scaling. RGB-D fitting is an estimate for an isolated, mostly visible object."""
import itertools

import numpy as np
from scipy.ndimage import binary_erosion, binary_dilation
from scipy.spatial import cKDTree

from .io import backproject, positive


def known_dimension(mesh, config):
    axis = config.get("axis", "longest")
    if axis not in ("x", "y", "z", "longest"):
        raise ValueError("scale.axis must be x, y, z or longest")
    extent = max(mesh.extents) if axis == "longest" else mesh.extents["xyz".index(axis)]
    factor = positive(config.get("size_mm"), "size_mm") / positive(float(extent), "mesh extent")
    return factor, {"method": "known_dimension", "axis": axis, "size_mm": config["size_mm"],
                    "quality": "dimension_constrained", "shape_accuracy_verified": False}


def similarity(source, target):
    """Least-squares proper-rotation Umeyama map: target = s * source @ R.T + t."""
    a, b = source.mean(0), target.mean(0)
    X, Y = source - a, target - b
    U, singular, Vt = np.linalg.svd(Y.T @ X / len(X))
    sign = np.ones(3)
    sign[-1] = np.linalg.det(U @ Vt)
    R = U @ np.diag(sign) @ Vt
    s = float(np.dot(singular, sign) / np.mean(np.sum(X * X, axis=1)))
    return s, R, b - s * (R @ a)


def pca(points):
    center = points.mean(0)
    _, axes = np.linalg.eigh(np.cov((points - center).T))
    axes = axes[:, ::-1]
    if np.linalg.det(axes) < 0:
        axes[:, -1] *= -1
    return center, axes


def axis_rotations():
    for order in itertools.permutations(range(3)):
        for signs in itertools.product([-1, 1], repeat=3):
            R = np.eye(3)[:, order] @ np.diag(signs)
            if np.linalg.det(R) > 0:
                yield R


def visible_points(points, K, shape, stride=3):
    h, w = shape
    valid = points[:, 2] > 1e-6
    idx = np.flatnonzero(valid)
    projected = points[valid] @ K.T
    uv = np.rint(projected[:, :2] / projected[:, 2:]).astype(int)
    good = (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h)
    idx, uv = idx[good], uv[good]
    cell = (uv[:, 1] // stride) * ((w + stride - 1) // stride) + uv[:, 0] // stride
    order = np.argsort(points[idx, 2], kind="stable")
    _, first = np.unique(cell[order], return_index=True)
    return idx[order[first]], uv[order[first]]


def fit_depth(mesh, depth_mm, K, mask, config):
    core = binary_erosion(mask, iterations=1)
    observed = backproject(depth_mm, K, core)
    valid_fraction = len(observed) / max(1, core.sum())
    if len(observed) < 150 or valid_fraction < 0.5:
        raise ValueError("Insufficient target depth: need >=150 pixels and >=50% valid depth inside mask")
    # Reject isolated speckle, while retaining actual object depth variation.
    lo, hi = np.percentile(observed[:, 2], [1, 99])
    observed = observed[(observed[:, 2] >= lo) & (observed[:, 2] <= hi)]
    rng = np.random.RandomState(42)
    if len(observed) > 2500:
        observed = observed[rng.choice(len(observed), 2500, replace=False)]
    from trimesh.sample import sample_surface
    samples, face_ids = sample_surface(mesh, 18000, seed=42)
    normals = np.asarray(mesh.face_normals)[face_ids]
    mc, ma = pca(samples)
    oc, oa = pca(observed)
    tree = cKDTree(observed)
    model_tree = cKDTree(samples)
    diameter = float(np.linalg.norm(np.ptp(observed, axis=0)))
    init = diameter / np.linalg.norm(np.ptp(samples, axis=0))
    bounds = config.get("scale_bounds_mm_per_unit", [init * 0.5, init * 3.0])
    lower, upper = [positive(float(v), "scale bound") for v in bounds]
    if lower >= upper:
        raise ValueError("Scale lower bound must be below upper bound")
    candidates = []

    def front_surface(camera_points, rotation, stride):
        # Front-face culling prevents samples from hidden rear surfaces leaking
        # through a sparse point z-buffer and biasing the scale downward.
        facing = np.einsum('ij,ij->i', normals @ rotation.T, camera_points) < 0
        indices = np.flatnonzero(facing)
        vi, uv = visible_points(camera_points[indices], K, mask.shape, stride=stride)
        return indices[vi], uv

    for permutation in axis_rotations():
        R = oa @ permutation @ ma.T
        s = float(np.clip(init, lower * 1.001, upper * 0.999))
        t = oc - s * (R @ mc)
        initial = s * samples @ R.T + t
        initial_vi, _ = front_surface(initial, R, 3)
        if len(initial_vi) > 64:
            t += oc - initial[initial_vi].mean(0)
        for _ in range(24):
            camera_points = s * samples @ R.T + t
            vi, _ = front_surface(camera_points, R, 3)
            if len(vi) < 64:
                break
            dist, match = tree.query(camera_points[vi])
            keep = dist < np.percentile(dist, 85)
            a, b = samples[vi[keep]], observed[match[keep]]
            # Observed-to-model correspondences prevent a fit to only a small mask patch.
            inverse = (observed - t) @ R / s
            d2, j2 = model_tree.query(inverse)
            k2 = d2 < np.percentile(d2, 90)
            a, b = np.vstack([a, samples[j2[k2]]]), np.vstack([b, observed[k2]])
            ns, nr, nt = similarity(a, b)
            ns = float(np.clip(ns, lower, upper))
            delta = abs(ns - s) / max(s, 1e-9) + np.linalg.norm(nt - t) / max(diameter, 1)
            s, R, t = ns, nr, nt
            if delta < 1e-5:
                break
        camera_points = s * samples @ R.T + t
        vi, uv = front_surface(camera_points, R, 2)
        if len(vi) < 64:
            continue
        raster = np.zeros(mask.shape, dtype=bool)
        raster[uv[:, 1], uv[:, 0]] = True
        raster = binary_dilation(raster, iterations=2)
        iou = float((raster & mask).sum() / max(1, (raster | mask).sum()))
        d, _ = cKDTree(camera_points[vi]).query(observed)
        z_observed = depth_mm[uv[:, 1], uv[:, 0]]
        on_target = mask[uv[:, 1], uv[:, 0]] & (z_observed > 0)
        z_error = float(np.median(np.abs(camera_points[vi[on_target], 2] - z_observed[on_target]))) if on_target.any() else diameter
        error = float(np.median(d))
        objective = error / max(diameter, 1) + z_error / max(diameter, 1) + 0.2 * (1 - iou)
        candidates.append((objective, s, R, t, iou, error, z_error))
    if not candidates:
        raise ValueError("RGB-D scale fitting found no valid alignment; use a measured dimension")
    max_error = float(config.get("max_residual_mm", max(5, diameter * 0.04)))
    def passes(c):
        return (c[4] >= float(config.get("min_mask_iou", 0.60)) and c[5] <= max_error
                and c[6] <= max_error and lower * 1.02 < c[1] < upper * 0.98)
    eligible = [c for c in candidates if passes(c)]
    _, s, R, t, iou, error, z_error = min(eligible or candidates, key=lambda x: x[0])
    accepted = bool(eligible)
    report = {"method": "depth_fit", "quality": "estimated" if accepted else "rejected",
              "mask_iou_approx": iou, "median_surface_residual_mm": error,
              "median_depth_residual_mm": z_error, "max_residual_mm": max_error,
              "valid_depth_fraction": valid_fraction, "scale_bounds_mm_per_unit": [lower, upper],
              "alignment_R": R.tolist(), "alignment_t_mm": t.tolist(),
              "accepted": bool(accepted), "ground_truth_used": False,
              "candidate_count": len(candidates), "passing_candidates": len(eligible),
              "limitation": "Partial-view similarity fit; shape errors, occlusion and symmetries can bias scale. Validate against a measured dimension for precision work."}
    return s, report
