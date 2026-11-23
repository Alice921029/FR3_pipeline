"""Compare an estimated pose with a ground-truth pose (evaluation only; never used to select a pose).

Symmetry handling (ground_truth.json "symmetry"):
  none         plain rotation angle
  sphere       rotation is not observable -> rot_err_deg = None
  cylinder_x/y/z  only the axis direction counts (either sign)
  cube         minimum over the 24 proper axis permutations
"""
import itertools

import numpy as np


def rotation_angle_deg(Ra, Rb):
    return float(np.degrees(np.arccos(np.clip((np.trace(Ra.T @ Rb) - 1) / 2, -1, 1))))


def cube_rotations():
    for order in itertools.permutations(range(3)):
        for signs in itertools.product([-1, 1], repeat=3):
            S = np.eye(3)[:, order] @ np.diag(signs)
            if np.linalg.det(S) > 0:
                yield S


def pose_error(T_estimated, T_truth, symmetry="none"):
    T_estimated, T_truth = np.asarray(T_estimated, float), np.asarray(T_truth, float)
    Re, Rt = T_estimated[:3, :3], T_truth[:3, :3]
    t_err_mm = float(np.linalg.norm(T_estimated[:3, 3] - T_truth[:3, 3]) * 1000)
    if symmetry == "sphere":
        rot = None
    elif symmetry.startswith("cylinder_"):
        axis = np.eye(3)[:, "xyz".index(symmetry[-1])]
        cosine = abs(float((Re @ axis) @ (Rt @ axis)))
        rot = float(np.degrees(np.arccos(np.clip(cosine, -1, 1))))
    elif symmetry == "cube":
        rot = min(rotation_angle_deg(Re @ S, Rt) for S in cube_rotations())
    elif symmetry == "none":
        rot = rotation_angle_deg(Re, Rt)
    else:
        raise ValueError("Unknown symmetry: " + symmetry)
    return {"t_err_mm": round(t_err_mm, 2), "rot_err_deg": None if rot is None else round(rot, 2),
            "rot_err_plain_deg": round(rotation_angle_deg(Re, Rt), 2), "symmetry": symmetry}
