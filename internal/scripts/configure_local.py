"""Locate this machine's existing installations; no package installation or dataset moves."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INTERNAL = Path(__file__).resolve().parents[1]


def main():
    dest = ROOT / "settings.local.json"
    if dest.exists():
        print("Keeping existing settings.local.json")
        return
    user = Path.home()
    desktop = user / "Desktop"
    candidates = [desktop / "SAM6D/SAM6D_Isaac_Test", desktop / "SAM6D_Isaac_Test"]
    sam_base = next((p for p in candidates if (p / "SAM-6D/SAM-6D").is_dir()), None)
    if sam_base is None:
        raise SystemExit("SAM-6D not found. Copy internal/config/settings.example.json to settings.local.json and set installation paths.")
    settings = {"sam6d_python": str(user / "anaconda3/envs/sam6d/python.exe"),
                "sam6d_root": str(sam_base / "SAM-6D/SAM-6D"),
                "trellis_python": str(user / "Documents/TRELLIS_Windows/env/python.exe"),
                "trellis_root": str(user / "Documents/TRELLIS_Windows"),
                "blender": str(sam_base / "tools/blender-3.3.1-windows-x64/blender.exe"),
                "pem_batch_size": 2}
    for k in ("sam6d_python", "trellis_python", "blender"):
        if not Path(settings[k]).is_file():
            raise SystemExit("Missing " + settings[k] + "; configure settings.local.json manually. See docs/SETUP.md")
    dest.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    print("Created " + str(dest))


if __name__ == "__main__":
    main()
