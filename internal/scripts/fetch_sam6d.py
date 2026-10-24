"""Fetch fixed SAM-6D source and apply our recorded Windows/custom-input corrections."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
INTERNAL = Path(__file__).resolve().parents[1]
REVISION = "1c2543b3b6faa1f1d81b3c7291f8b371d71e50c2"


def git(*args, cwd=None):
    return subprocess.run(["git", *map(str, args)], cwd=cwd, check=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--destination", type=Path, default=ROOT / "third_party/SAM-6D")
    a = p.parse_args()
    target = a.destination.resolve()
    if target.exists():
        raise SystemExit("Destination exists. Keeping existing source; choose a new --destination.")
    target.parent.mkdir(parents=True, exist_ok=True)
    git("clone", "https://github.com/JiehongLin/SAM-6D.git", target)
    git("checkout", "--detach", REVISION, cwd=target)
    patch = INTERNAL / "environment/sam6d-windows.patch"
    git("apply", "--check", patch, cwd=target)
    git("apply", patch, cwd=target)
    print("Set sam6d_root to " + str(target / "SAM-6D"))


if __name__ == "__main__":
    main()
