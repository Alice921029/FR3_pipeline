"""Linux launcher (system python3, standard library only): run the pipeline with the SAM-6D Python.

  bash Run_SAM6D.sh <job.json> [--check]
  bash Run_SAM6D.sh --samples [--check] [--only mug,banana]
  bash Run_SAM6D.sh --doctor
"""
import json
import os
from pathlib import Path
import sys

PIPELINE = Path(__file__).resolve().parents[1]
ROOT = PIPELINE.parent
USAGE = __doc__.split("\n", 2)[2]


def main(args):
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    settings_path = ROOT / "settings.local.json"
    if not settings_path.is_file():
        print("settings.local.json not found. Run: bash Setup_SAM6D.sh (or copy pipeline/config/settings.example.json)")
        return 1
    python = Path(json.loads(settings_path.read_text(encoding="utf-8-sig"))["sam6d_python"])
    python = python if python.is_absolute() else ROOT / python
    if not python.is_file():
        print("sam6d_python not found: " + str(python))
        return 1
    if args[0] == "--doctor":
        command = [str(PIPELINE / "scripts/doctor.py")]
    elif args[0] == "--samples":
        command = [str(PIPELINE / "run_samples.py")] + args[1:]
    else:
        command = [str(PIPELINE / "run_sam6d.py"), "--job", args[0]] + args[1:]
    sys.path.insert(0, str(PIPELINE))
    from fr3.runtime import model_environment
    env = model_environment(python)
    os.execve(str(python), [str(python)] + command + ["--settings", str(settings_path)], env)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
