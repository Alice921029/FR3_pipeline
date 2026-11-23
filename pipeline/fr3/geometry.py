"""Small geometry helpers shared by the pose checks."""
import numpy as np


def visible_points(points, K, shape, stride=3):
    """Z-buffer camera-frame points on a coarse pixel grid; returns (indices, integer pixel coordinates)."""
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
