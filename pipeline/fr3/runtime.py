"""Environment isolation shared by the launcher, GPU checks and model workers."""
import os
from pathlib import Path
import subprocess
import sys


def model_environment(python, base=None):
    env = dict(os.environ if base is None else base)
    executable = Path(python).absolute()
    windows = os.name == 'nt'
    prefix = executable.parent if windows else executable.parent.parent
    sep = os.pathsep
    bins = [prefix / 'Library/bin', prefix / 'Scripts', prefix] if windows else [prefix / 'bin']
    env['PATH'] = sep.join(map(str, bins)) + sep + env.get('PATH', '')
    # Never inherit a different activated Conda/venv's Python packages or libraries.
    env.pop('PYTHONHOME', None)
    env.pop('VIRTUAL_ENV', None)
    env['CONDA_PREFIX'] = str(prefix)
    if not windows:
        inherited = env.get('LD_LIBRARY_PATH', '').split(sep)
        active = (base or os.environ).get('CONDA_PREFIX')
        inherited = [p for p in inherited if p and (not active or not Path(p).is_relative_to(Path(active)))]
        env['LD_LIBRARY_PATH'] = sep.join([str(prefix / 'lib'), str(prefix / 'lib64')] + inherited)
    if (prefix / 'bin' / ('nvcc.exe' if windows else 'nvcc')).is_file():
        env['CUDA_HOME'] = str(prefix)
    else:
        env.pop('CUDA_HOME', None)
        env.pop('CUDA_PATH', None)
    return env


def open_path(path):
    path = str(Path(path).resolve())
    if os.name == 'nt':
        os.startfile(path)
    else:
        subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', path],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
