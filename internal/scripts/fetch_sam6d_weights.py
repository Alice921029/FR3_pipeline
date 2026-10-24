"""Download SAM-6D checkpoints, verifying the recorded SHA256 baseline."""
import argparse
import json
from pathlib import Path
import urllib.request

from setup_common import sha256

ROOT = Path(__file__).resolve().parents[2]
INTERNAL = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True, help="Directory containing Instance_Segmentation_Model and Pose_Estimation_Model")
    a = p.parse_args()
    lock = json.loads((INTERNAL / 'environment/sam6d-weights.json').read_text(encoding='utf-8'))
    for item in lock['files']:
        target = a.root / item['path']
        if target.is_file() and sha256(target) == item['sha256']:
            print('Verified existing ' + target.name)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix('.part')
        print('Downloading ' + target.name, flush=True)
        if item.get('gdrive_id'):
            import gdown
            result = gdown.download(id=item['gdrive_id'], output=str(partial), quiet=False)
            if not result:
                raise RuntimeError('Google Drive checkpoint download failed')
        else:
            urllib.request.urlretrieve(item['url'], partial)
        if sha256(partial) != item['sha256']:
            raise ValueError('Checkpoint checksum mismatch: ' + target.name)
        partial.replace(target)
    print('All SAM-6D checkpoint hashes verified')


if __name__ == '__main__':
    main()
