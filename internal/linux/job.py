"""Prepare a folder job in the SAM Python and run it without editing JSON."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

INTERNAL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(INTERNAL))
from fr3.io import write_json
from fr3.jobs import discover_folder


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input-dir', type=Path, required=True)
    p.add_argument('--settings', required=True)
    p.add_argument('--box', type=float, nargs=4)
    p.add_argument('--mask', type=Path)
    p.add_argument('--reference', type=Path, nargs='+')
    p.add_argument('--size-mm', type=float)
    p.add_argument('--check', action='store_true')
    p.add_argument('--prepare-only', action='store_true')
    p.add_argument('--output', type=Path)
    args = p.parse_args()
    job = discover_folder(args.input_dir.resolve())
    manual = args.box is not None or args.mask is not None or args.size_mm is not None
    job['target_selection'] = {'mode': 'manual' if manual else 'automatic'}
    if not manual:
        job['query'].update(mask=None, target_box=None)
    if args.reference:
        job['reference_images'] = [str(path.resolve()) for path in args.reference]
    if args.box:
        job['query']['target_box'] = args.box
    if args.mask:
        job['query']['mask'] = str(args.mask.resolve())
    if args.size_mm is not None:
        job['scale'] = {'method': 'known_dimension', 'axis': 'longest', 'size_mm': args.size_mm}
    # Ephemeral job only; the runner snapshots all inputs/configuration into each run.
    with tempfile.TemporaryDirectory(prefix='fr3-job-') as temporary:
        config = Path(temporary) / 'job.json'
        write_json(config, job)
        command = [sys.executable, str(INTERNAL / 'run_pipeline.py'), '--settings', args.settings, '--config', str(config)]
        for key in ('check', 'prepare_only'):
            if getattr(args, key):
                command.append('--' + key.replace('_', '-'))
        if args.output:
            command += ['--output', str(args.output)]
        return subprocess.call(command)


if __name__ == '__main__':
    sys.exit(main())
