"""Compare a finished run's pose.json with a ground-truth file (evaluation only).

  python pipeline/evaluate.py --run runs/<run> --truth samples/mug/evaluation/ground_truth.json

ground_truth.json: {"T_camera_cad_m": 4x4, "symmetry": "none|sphere|cylinder_x|cylinder_y|cylinder_z|cube"}
Writes <run>/evaluation.json and refreshes <run>/report.html.
"""
import argparse
import json
from pathlib import Path
import sys

PIPELINE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPELINE))


def evaluate(run, truth_path):
    from fr3.evaluation import pose_error
    from fr3.io import read_json, write_json
    from fr3.report import write_report
    run = Path(run)
    truth = read_json(truth_path)
    pose = read_json(run / "pose.json")
    result = pose_error(pose.get("T_camera_cad_m", pose["T_camera_object_m"]), truth["T_camera_cad_m"],
                        truth.get("symmetry", "none"))
    result.update(truth=str(Path(truth_path).resolve()), note="Evaluation only; ground truth is never a pipeline input")
    write_json(run / "evaluation.json", result)
    write_report(run)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", required=True, type=Path)
    p.add_argument("--truth", required=True, type=Path)
    a = p.parse_args()
    print(json.dumps(evaluate(a.run, a.truth), indent=2))


if __name__ == "__main__":
    main()
