"""Fetch the fixed SAM-6D source revision and apply this project's patches.

  python fetch_sam6d.py --destination third_party/SAM-6D      new clone + all patches
  python fetch_sam6d.py --patch-existing <SAM-6D repository>  add missing patches to an existing clone

Patches (pipeline/environment):
  sam6d-windows.patch          MSVC build, clear errors when nothing is detected, template colour option
  sam6d-single-proposal.patch  ISM crashed with "expected 3, got 2" when only one proposal remained
"""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
PIPELINE = Path(__file__).resolve().parents[1]
REVISION = "1c2543b3b6faa1f1d81b3c7291f8b371d71e50c2"
PATCHES = ("environment/sam6d-windows.patch", "environment/sam6d-single-proposal.patch")


def git(*args, cwd=None):
    return subprocess.run(["git", *map(str, args)], cwd=cwd, check=True)


def apply_patches(repository):
    """Apply each patch once; a patch that is already present is left untouched."""
    for name in PATCHES:
        patch = PIPELINE / name
        present = subprocess.run(["git", "apply", "--reverse", "--check", str(patch)], cwd=repository,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        if present:
            print("Already applied: " + patch.name)
            continue
        git("apply", "--check", patch, cwd=repository)
        git("apply", patch, cwd=repository)
        print("Applied: " + patch.name)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--destination", type=Path, default=ROOT / "third_party/SAM-6D")
    group.add_argument("--patch-existing", type=Path, help="Existing SAM-6D git repository (parent of SAM-6D/SAM-6D)")
    a = p.parse_args()
    if a.patch_existing:
        apply_patches(a.patch_existing.resolve())
        return
    target = a.destination.resolve()
    if target.exists():
        raise SystemExit("Destination exists. Keeping existing source; use --patch-existing or a new --destination.")
    target.parent.mkdir(parents=True, exist_ok=True)
    git("clone", "https://github.com/JiehongLin/SAM-6D.git", target)
    git("checkout", "--detach", REVISION, cwd=target)
    apply_patches(target)
    print("Set sam6d_root to " + str(target / "SAM-6D"))


if __name__ == "__main__":
    main()
