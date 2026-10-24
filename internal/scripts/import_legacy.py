"""Copy a small, independent demo from the existing experiment folders into data/."""
import argparse
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
INTERNAL = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--desktop", type=Path, default=Path.home() / "Desktop")
    a = p.parse_args()
    source = a.desktop / "SAM6D_trellis/Mug"
    legacy = a.desktop / "IsaacSim_TRELLIS_MV4_20261012/pipelines/isaac_trellis_mv4/runs/sam6d_ycb_mug_20261019_v3"
    target = ROOT / "data/mug_demo"
    if target.exists():
        raise SystemExit("Demo already exists; keeping existing data: " + str(target))
    required = [source / "rgba" / ("view_%02d.png" % i) for i in range(1, 5)]
    required += [source / "capture_info.json"]
    required += [legacy / "query" / name for name in ("rgb.png", "depth.png", "camera.json")]
    for path in required:
        if not path.is_file():
            raise FileNotFoundError(path)
    target.mkdir(parents=True)
    shutil.copytree(source / "rgba", target / "reference")
    query = target / "query"
    query.mkdir()
    for path in required[-3:]:
        shutil.copy2(path, query / path.name)
    info = json.loads((source / "capture_info.json").read_text(encoding="utf-8"))
    job = {"name": "mug_demo", "reference_images": ["data/mug_demo/reference/view_01.png"],
           "reference_masks": [], "existing_mesh": None,
           "query": {"rgb": "data/mug_demo/query/rgb.png", "depth": "data/mug_demo/query/depth.png", "camera": "data/mug_demo/query/camera.json", "mask": None, "target_box": [208,130,436,346]},
           "scale": {"method": "depth_fit"},
           "trellis": {"seed": 42, "steps": 12}}
    dest = ROOT / "mug_demo.local.json"
    dest.write_text(json.dumps(job, indent=2), encoding="utf-8")
    print("Imported reference RGBAs + independent query RGB-D; source folders unchanged.")
    print("Run Run_Pipeline.cmd -Config " + str(dest))


if __name__ == "__main__":
    main()
