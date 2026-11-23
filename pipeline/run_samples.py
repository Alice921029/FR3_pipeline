"""Run SAM-6D on every samples/<object>/job.json and compare each pose with its ground truth.

  <sam6d_python> pipeline/run_samples.py                 all samples
  <sam6d_python> pipeline/run_samples.py --only mug,banana

Writes runs/samples_<time>/summary.json and summary.md; one sub-folder per sample.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
import time
import traceback

PIPELINE = Path(__file__).resolve().parent
ROOT = PIPELINE.parent
sys.path.insert(0, str(PIPELINE))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--samples", type=Path, default=ROOT / "samples")
    p.add_argument("--only", help="Comma-separated sample folder names")
    p.add_argument("--settings", type=Path, default=ROOT / "settings.local.json")
    p.add_argument("--check", action="store_true", help="Validate all sample inputs only")
    a = p.parse_args()
    import run_sam6d
    from evaluate import evaluate
    jobs = sorted(a.samples.glob("*/job.json"))
    if a.only:
        wanted = set(a.only.split(","))
        jobs = [j for j in jobs if j.parent.name in wanted]
    if not jobs:
        raise SystemExit("No sample job.json found")
    folder = ROOT / "runs" / ("samples_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    rows = []
    for job in jobs:
        name = job.parent.name
        args = ["--job", str(job), "--settings", str(a.settings)]
        if a.check:
            run_sam6d.main(args + ["--check"])
            continue
        print("\n===== " + name, flush=True)
        row = {"sample": name}
        started = time.perf_counter()
        try:
            out = run_sam6d.main(args + ["--output", str(folder / name)])
            row["completed"] = True
            truth = job.parent / "evaluation/ground_truth.json"
            if truth.is_file():
                row.update(evaluate(out, truth))
        except Exception as exc:
            traceback.print_exc()
            row.update(completed=False, error=type(exc).__name__ + ": " + str(exc))
        row["seconds"] = round(time.perf_counter() - started, 1)
        status = folder / name / "run_status.json"
        if status.is_file():
            row["timings_seconds"] = json.loads(status.read_text(encoding="utf-8"))["timings_seconds"]
        rows.append(row)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "summary.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    if a.check:
        print("ALL SAMPLE INPUTS PASSED (%d)" % len(jobs))
        return
    lines = ["| 樣本 | 完成 | 平移誤差 mm | 旋轉誤差 ° | 對稱 | 秒 |", "|---|---|---|---|---|---|"]
    for r in rows:
        rot = r.get("rot_err_deg")
        lines.append("| %s | %s | %s | %s | %s | %s |" % (r["sample"], "是" if r["completed"] else "否：" + r.get("error", "")[:60],
                     r.get("t_err_mm", "-"), "-" if rot is None else rot, r.get("symmetry", "-"), r["seconds"]))
    (folder / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines) + "\nSUMMARY " + str(folder / "summary.md"))


if __name__ == "__main__":
    main()
