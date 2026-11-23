"""Download the four SAM-6D checkpoints and verify the recorded SHA256 of each."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

PIPELINE = Path(__file__).resolve().parents[1]


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True, help="Folder containing Instance_Segmentation_Model and Pose_Estimation_Model")
    a = p.parse_args()
    lock = json.loads((PIPELINE / "environment/sam6d-weights.json").read_text(encoding="utf-8"))
    for item in lock["files"]:
        target = a.root / item["path"]
        if target.is_file() and sha256(target) == item["sha256"]:
            print("Verified existing " + target.name)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".part")
        print("Downloading " + target.name, flush=True)
        if item.get("gdrive_id"):
            import gdown
            if not gdown.download(id=item["gdrive_id"], output=str(partial), quiet=False):
                raise RuntimeError("Google Drive checkpoint download failed")
        else:
            urllib.request.urlretrieve(item["url"], partial)
        if sha256(partial) != item["sha256"]:
            raise ValueError("Checkpoint checksum mismatch: " + target.name)
        partial.replace(target)
    print("All SAM-6D checkpoint hashes verified")


if __name__ == "__main__":
    main()
