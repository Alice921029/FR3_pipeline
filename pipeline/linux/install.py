"""Linux x86_64 installer: isolated SAM-6D environment (Python 3.9, CUDA 11.8) + Blender 3.3.1.

  bash Setup_SAM6D.sh [--runtime-root ~/.local/share/sam6d_pipeline] [--conda /path/to/conda] [--check-only]
"""
import argparse
import ctypes.util
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

PIPELINE = Path(__file__).resolve().parents[1]
ROOT = PIPELINE.parent
sys.path.insert(0, str(PIPELINE))
BLENDER_URL = "https://download.blender.org/release/Blender3.3/blender-3.3.1-linux-x64.tar.xz"
BLENDER_SHA256 = "3089a485dd621785d7a702089aba72d07b8f733a362e901ec1449b9a379546f2"
PROFILE = {"schema": 2, "profile": "linux-sam6d-cu118"}


def preflight(conda, runtime):
    if platform.machine() != "x86_64":
        raise ValueError("This installer targets Linux x86_64; ARM/Jetson is not supported.")
    conda = conda or os.environ.get("CONDA_EXE") or shutil.which("conda")
    conda = shutil.which(conda) if conda else None
    if not conda:
        raise ValueError("Conda not found. Install Miniconda/Anaconda, or pass --conda /path/to/conda.")
    missing = [name for name in ("git", "gcc-11", "g++-11", "make", "nvidia-smi") if not shutil.which(name)]
    if missing:
        raise ValueError("Missing prerequisites: " + ", ".join(missing) + ". See README.md (Linux setup).")
    libraries = [name for name in ("GL", "EGL", "Xrender", "Xi", "Xxf86vm", "Xfixes", "Xcursor", "Xrandr", "gomp")
                 if not ctypes.util.find_library(name)]
    if libraries:
        raise ValueError("Missing Blender system libraries: " + ", ".join(libraries) + ". See README.md (Linux setup).")
    ancestor = runtime.expanduser().resolve()
    while not ancestor.exists():
        ancestor = ancestor.parent
    if shutil.disk_usage(ancestor).free < 20 * 1024**3:
        raise ValueError("Prepare at least 20 GiB free for the environment, checkpoints and results.")
    print("Preflight passed: Linux x86_64, compiler, NVIDIA driver, libraries, Conda and disk.", flush=True)
    return conda


def extract_blender(archive, destination):
    destination = destination.resolve()
    with tarfile.open(archive, "r:xz") as stream:
        for member in stream.getmembers():
            target = (destination / member.name).resolve()
            if not target.is_relative_to(destination):
                raise ValueError("Archive path outside runtime directory")
            if member.issym() or member.islnk():
                link = (target.parent / member.linkname) if member.issym() else (destination / member.linkname)
                if not link.resolve().is_relative_to(destination):
                    raise ValueError("Archive link outside runtime directory")
            elif not (member.isdir() or member.isfile()):
                raise ValueError("Unsupported archive member: " + member.name)
        stream.extractall(destination)


def save_checked_settings(settings, destination):
    """Replace settings.local.json only after the real GPU check passes."""
    destination = destination.resolve()
    with tempfile.NamedTemporaryFile(mode="w", suffix=".local.json", dir=destination.parent, encoding="utf-8",
                                     delete=False) as stream:
        json.dump(settings, stream, indent=2)
        candidate = Path(stream.name)
    try:
        from fr3.runtime import model_environment
        subprocess.run([settings["sam6d_python"], str(PIPELINE / "scripts/doctor.py"), "--settings", str(candidate)],
                       env=model_environment(settings["sam6d_python"]), check=True)
        if destination.is_file():
            shutil.copy2(destination, destination.with_name("settings.previous.local.json"))
        candidate.replace(destination)
        print("GPU checks passed. Saved " + str(destination), flush=True)
    finally:
        candidate.unlink(missing_ok=True)


def install(runtime, conda, settings_path):
    from fr3.runtime import model_environment
    marker = runtime / ".sam6d-pipeline.json"
    if runtime.exists() and any(runtime.iterdir()) and not marker.is_file():
        raise ValueError("Runtime directory is not managed by this installer. Choose an empty --runtime-root.")
    runtime.mkdir(parents=True, exist_ok=True)
    if marker.is_file() and json.loads(marker.read_text()) != PROFILE:
        raise ValueError("Unknown runtime profile; choose a new --runtime-root.")
    marker.write_text(json.dumps(PROFILE), encoding="utf-8")
    log_path = runtime / "setup.log"
    with log_path.open("a", encoding="utf-8") as log:
        def run(command, env=None, cwd=ROOT):
            command = list(map(str, command))
            print("SETUP " + " ".join(command), flush=True)
            log.write("\nSETUP " + repr(command) + "\n")
            proc = subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace")
            for line in proc.stdout:
                print(line, end="", flush=True)
                log.write(line)
            if proc.wait():
                raise RuntimeError("Installation stopped; fix the error above and rerun Setup_SAM6D.sh. Log: " + str(log_path))

        sam = runtime / "sam6d-env"
        if not (sam / "bin/python").is_file():
            run([conda, "create", "--prefix", sam, "--override-channels", "-c", "conda-forge", "python=3.9.23", "pip", "-y"])
        run([conda, "install", "--prefix", sam, "--override-channels", "-c", "nvidia/label/cuda-11.8.0", "cuda-toolkit=11.8", "-y"])
        python = sam / "bin/python"
        env = model_environment(python)
        env.update(CC=shutil.which("gcc-11"), CXX=shutil.which("g++-11"), MAX_JOBS="4", PYTHONIOENCODING="utf-8")
        run([python, "-m", "pip", "install", "pip==23.3.2", "setuptools==68.2.2", "wheel==0.41.3"], env)
        run([python, "-m", "pip", "install", "torch==2.0.0", "torchvision==0.15.1", "xformers==0.0.18",
             "--index-url", "https://download.pytorch.org/whl/cu118"], env)
        run([python, "-m", "pip", "install", "-r", PIPELINE / "environment/sam6d-requirements.txt"], env)
        repository = runtime / "SAM-6D"
        if not repository.exists():
            run([python, PIPELINE / "scripts/fetch_sam6d.py", "--destination", repository], env)
        else:
            run([python, PIPELINE / "scripts/fetch_sam6d.py", "--patch-existing", repository], env)
        code = repository / "SAM-6D"
        arch = subprocess.check_output([str(python), "-c",
            "import torch; a=torch.cuda.get_device_capability(); assert (7,5)<=a<=(9,0), 'Supported GPU compute capability is 7.5 through 9.0'; print('.'.join(map(str,a)))"],
            env=env, text=True).strip().splitlines()[-1]
        env["TORCH_CUDA_ARCH_LIST"] = arch
        try:
            run([python, "-m", "pip", "install", ".", "--no-build-isolation"], env, cwd=code / "Pose_Estimation_Model/model/pointnet2")
        except RuntimeError as exc:
            print("WARNING pointnet2 CUDA build failed; PEM will use pipeline/pointnet2_torch. " + str(exc), flush=True)
        run([python, PIPELINE / "scripts/fetch_sam6d_weights.py", "--root", code], env)
        blender = runtime / "blender-3.3.1-linux-x64/blender"
        if not blender.is_file():
            archive = runtime / "blender-3.3.1-linux-x64.tar.xz"
            if not archive.is_file():
                print("SETUP Downloading Blender 3.3.1", flush=True)
                temporary = archive.with_suffix(".part")
                urllib.request.urlretrieve(BLENDER_URL, temporary)
                temporary.replace(archive)
            digest = hashlib.sha256()
            with archive.open("rb") as stream:
                for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != BLENDER_SHA256:
                raise ValueError("Blender SHA256 mismatch. Remove the archive and rerun setup: " + str(archive))
            extract_blender(archive, runtime)
        settings = dict(sam6d_python=str(python), sam6d_root=str(code), blender=str(blender), pem_batch_size=2,
                        pointnet2_backend="auto")
        save_checked_settings(settings, settings_path)
    print("Setup complete. Try: bash Run_SAM6D.sh samples/mug/job.json", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runtime-root", type=Path, default=Path.home() / ".local/share/sam6d_pipeline")
    p.add_argument("--conda")
    p.add_argument("--settings", type=Path, default=ROOT / "settings.local.json")
    p.add_argument("--check-only", action="store_true")
    a = p.parse_args()
    conda = preflight(a.conda, a.runtime_root)
    if not a.check_only:
        install(a.runtime_root.expanduser().resolve(), conda, a.settings)


if __name__ == "__main__":
    main()
