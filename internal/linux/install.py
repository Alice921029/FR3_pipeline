"""Repeatable Linux x86_64 installer for two isolated NVIDIA model environments."""
import ctypes.util
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import urllib.request

INTERNAL = Path(__file__).resolve().parents[1]
ROOT = INTERNAL.parent
BLENDER_URL = 'https://download.blender.org/release/Blender3.3/blender-3.3.1-linux-x64.tar.xz'
BLENDER_SHA256 = '3089a485dd621785d7a702089aba72d07b8f733a362e901ec1449b9a379546f2'


def preflight(conda, runtime):
    if platform.machine() != 'x86_64':
        raise ValueError('This installer targets Linux x86_64; ARM/Jetson is not supported.')
    conda = conda or os.environ.get('CONDA_EXE') or shutil.which('conda')
    conda = shutil.which(conda) if conda else None
    if not conda:
        raise ValueError('Conda not found. Install Miniconda/Anaconda, or pass --conda /path/to/conda.')
    missing = [name for name in ('git', 'gcc-11', 'g++-11', 'make', 'nvidia-smi') if not shutil.which(name)]
    if missing:
        raise ValueError('Missing prerequisites: ' + ', '.join(missing) + '. See docs/LINUX.md.')
    libraries = [name for name in ('GL', 'EGL', 'Xrender', 'Xi', 'Xxf86vm', 'Xfixes', 'Xcursor', 'Xrandr', 'gomp')
                 if not ctypes.util.find_library(name)]
    if libraries:
        raise ValueError('Missing Blender/Open3D system libraries: ' + ', '.join(libraries) + '. See docs/LINUX.md.')
    output = subprocess.check_output(['nvidia-smi', '--query-gpu=driver_version', '--format=csv,noheader'], text=True)
    versions = [tuple(map(int, line.strip().split('.'))) for line in output.splitlines() if line.strip()]
    if not versions or min(versions) < (550, 54, 14):
        raise ValueError('NVIDIA Linux driver >=550.54.14 is required for the pinned CUDA 12.4 stack.')
    ancestor = runtime.expanduser().resolve()
    while not ancestor.exists():
        ancestor = ancestor.parent
    if shutil.disk_usage(ancestor).free < 35 * 1024**3:
        raise ValueError('Prepare at least 35 GiB free for environments, models, downloads and initial results.')
    print('Preflight passed: Linux x86_64, compiler, driver, libraries, Conda and disk. No model/GPU kernel test performed.', flush=True)
    return conda


def extract_blender(archive, destination):
    destination = destination.resolve()
    with tarfile.open(archive, 'r:xz') as stream:
        for member in stream.getmembers():
            target = (destination / member.name).resolve()
            if not target.is_relative_to(destination):
                raise ValueError('Archive path outside runtime directory')
            if member.issym() or member.islnk():
                link = (target.parent / member.linkname) if member.issym() else (destination / member.linkname)
                if not link.resolve().is_relative_to(destination):
                    raise ValueError('Archive link outside runtime directory')
            elif not (member.isdir() or member.isfile()):
                raise ValueError('Unsupported archive member: ' + member.name)
        stream.extractall(destination)


def install(runtime, conda, settings_path):
    from fr3.runtime import model_environment
    from linux.entry import checked_settings
    marker = runtime / '.fr3-linux.json'
    if runtime.exists() and any(runtime.iterdir()) and not marker.is_file():
        raise ValueError('Runtime directory is not managed by FR3. Choose an empty --runtime-root, or register existing environments via configure.')
    runtime.mkdir(parents=True, exist_ok=True)
    if marker.is_file() and json.loads(marker.read_text()) != {'schema': 1, 'profile': 'linux-cu118-cu124'}:
        raise ValueError('Unknown runtime profile; choose a new --runtime-root.')
    marker.write_text(json.dumps({'schema': 1, 'profile': 'linux-cu118-cu124'}), encoding='utf-8')
    log_path = runtime / 'setup.log'
    with log_path.open('a', encoding='utf-8') as log:
        def run(command, env=None, cwd=ROOT):
            command = list(map(str, command))
            print('SETUP ' + ' '.join(command), flush=True)
            log.write('\nSETUP ' + repr(command) + '\n')
            log.flush()
            proc = subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding='utf-8', errors='replace')
            try:
                for line in proc.stdout:
                    print(line, end='', flush=True)
                    log.write(line)
                    log.flush()
                if proc.wait():
                    raise RuntimeError('Installation stopped; fix the error above and rerun Setup_Pipeline.sh. Log: ' + str(log_path))
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait()

        sam = runtime / 'sam6d-env'
        trellis = runtime / 'trellis'
        for prefix, version in ((sam, '3.9.23'), (trellis / 'env', '3.10')):
            if not (prefix / 'bin/python').is_file():
                run([conda, 'create', '--prefix', prefix, '--override-channels', '-c', 'conda-forge',
                     'python=' + version, 'pip', 'tk', '-y'])
        run([conda, 'install', '--prefix', sam, '--override-channels', '-c', 'nvidia/label/cuda-11.8.0',
             'cuda-toolkit=11.8', '-y'])
        sam_python = sam / 'bin/python'
        sam_env = model_environment(sam_python)
        sam_env.update(CC=shutil.which('gcc-11'), CXX=shutil.which('g++-11'), MAX_JOBS='4', PYTHONIOENCODING='utf-8')
        run([sam_python, '-m', 'pip', 'install', 'pip==23.3.2', 'setuptools==68.2.2', 'wheel==0.41.3'], sam_env)
        run([sam_python, '-m', 'pip', 'install', 'torch==2.0.0', 'torchvision==0.15.1', 'xformers==0.0.18',
             '--index-url', 'https://download.pytorch.org/whl/cu118'], sam_env)
        run([sam_python, '-m', 'pip', 'install', '-r', INTERNAL / 'environment/sam6d-linux.txt'], sam_env)
        repository = runtime / 'SAM-6D'
        if not repository.exists():
            run([sam_python, INTERNAL / 'scripts/fetch_sam6d.py', '--destination', repository], sam_env)
        else:
            from scripts.fetch_sam6d import REVISION
            if subprocess.check_output(['git', '-C', str(repository), 'rev-parse', 'HEAD'], text=True).strip() != REVISION:
                raise ValueError('Existing SAM-6D source revision differs; choose a new --runtime-root.')
            # Require the recorded patch to be present; never reset/overwrite local source.
            run(['git', '-C', repository, 'apply', '--reverse', '--check', INTERNAL / 'environment/sam6d-windows.patch'])
        sam_code = repository / 'SAM-6D'
        arch = subprocess.check_output([str(sam_python), '-c',
            "import torch; a=torch.cuda.get_device_capability(); assert (7,5)<=a<=(9,0), 'Supported GPU compute capability is 7.5 through 9.0'; print('.'.join(map(str,a)))"],
            env=sam_env, text=True).strip().splitlines()[-1]
        sam_env['TORCH_CUDA_ARCH_LIST'] = arch
        run([sam_python, '-m', 'pip', 'install', '.', '--no-build-isolation'], sam_env,
            cwd=sam_code / 'Pose_Estimation_Model/model/pointnet2')
        run([sam_python, INTERNAL / 'scripts/fetch_sam6d_weights.py', '--root', sam_code], sam_env)
        trellis_python = trellis / 'env/bin/python'
        trellis_env = model_environment(trellis_python)
        trellis_env['PYTHONIOENCODING'] = 'utf-8'
        run([trellis_python, '-m', 'pip', 'install', 'torch==2.5.1', 'torchvision==0.20.1', 'xformers==0.0.28.post3',
             '--index-url', 'https://download.pytorch.org/whl/cu124'], trellis_env)
        run([trellis_python, '-m', 'pip', 'install', '-r', INTERNAL / 'environment/trellis-linux.txt'], trellis_env)
        for script in ('native_source.py', 'native_cache.py'):
            run([trellis_python, INTERNAL / 'scripts' / script, '--model-root', trellis], trellis_env)
        trellis_env['U2NET_HOME'] = str(trellis / 'cache/rembg')
        run([trellis_python, '-c', "import rembg; rembg.new_session('u2netp',providers=['CPUExecutionProvider'])"], trellis_env)
        blender = runtime / 'blender-3.3.1-linux-x64/blender'
        if not blender.is_file():
            archive = runtime / 'blender-3.3.1-linux-x64.tar.xz'
            if not archive.is_file():
                print('SETUP Downloading Blender 3.3.1', flush=True)
                temporary = archive.with_suffix('.part')
                urllib.request.urlretrieve(BLENDER_URL, temporary)
                temporary.replace(archive)
            digest = hashlib.sha256()
            with archive.open('rb') as stream:
                for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
                    digest.update(chunk)
            if digest.hexdigest() != BLENDER_SHA256:
                raise ValueError('Blender SHA256 mismatch. Remove the archive and rerun setup: ' + str(archive))
            extract_blender(archive, runtime)
        settings = dict(sam6d_python=str(sam_python), sam6d_root=str(sam_code), trellis_python=str(trellis_python),
                        trellis_root=str(trellis), blender=str(blender), pem_batch_size=2)
        checked_settings(settings, settings_path)
    print('Setup complete. Desktop: bash Run_Pipeline.sh\nServer: bash Run_Pipeline.sh --config examples/mug/job.json', flush=True)
