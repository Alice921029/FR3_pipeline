"""Linux launch/configuration entry. Bootstrap uses only the Python standard library."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

INTERNAL = Path(__file__).resolve().parents[1]
ROOT = INTERNAL.parent
sys.path.insert(0, str(INTERNAL))
from fr3.runtime import model_environment

KEYS = ('sam6d_python', 'sam6d_root', 'trellis_python', 'trellis_root', 'blender')


def load_settings(path):
    settings = json.loads(path.read_text(encoding='utf-8-sig'))
    for key in KEYS:
        value = Path(settings[key]).expanduser()
        value = (path.parent / value).resolve() if not value.is_absolute() else value.resolve()
        if not (value.is_dir() if key.endswith('_root') else value.is_file()):
            raise ValueError('%s does not exist: %s' % (key, value))
        if key in ('sam6d_python', 'trellis_python', 'blender') and not os.access(value, os.X_OK):
            raise ValueError('Not executable: ' + str(value))
        settings[key] = str(value)
    return settings


def checked_settings(settings, destination):
    """Only replace a user's configuration after input and real GPU checks pass."""
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', suffix='.local.json', dir=destination.parent,
                                     encoding='utf-8', delete=False) as stream:
        json.dump(settings, stream, indent=2)
        candidate = Path(stream.name)
    try:
        resolved = load_settings(candidate)
        python = resolved['sam6d_python']
        env = model_environment(python)
        subprocess.run([python, str(INTERNAL / 'run_pipeline.py'), '--settings', str(candidate),
                        '--config', str(ROOT / 'examples/mug/job.json'), '--check'], env=env, check=True)
        subprocess.run([python, str(INTERNAL / 'scripts/doctor.py'), '--settings', str(candidate)], env=env, check=True)
        if destination.is_file():
            shutil.copy2(destination, destination.with_name('settings.previous.local.json'))
        candidate.replace(destination)
        print('GPU checks passed. Saved ' + str(destination), flush=True)
    finally:
        candidate.unlink(missing_ok=True)


def configure_gui(destination):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    import threading
    window = tk.Tk()
    window.title('FR3_pipeline | Linux 環境設定')
    form = ttk.Frame(window, padding=16)
    form.pack(fill='both', expand=True)
    ttk.Label(form, text='首次自動安裝：在終端執行 bash Setup_Pipeline.sh\n已有環境：在此選擇路徑，通過 GPU 檢查後儲存。').grid(row=0, column=0, columnspan=3, sticky='w')
    current = json.loads(destination.read_text(encoding='utf-8-sig')) if destination.is_file() else {}
    fields = {}
    for row, key in enumerate(KEYS, 1):
        fields[key] = tk.StringVar(value=current.get(key, ''))
        ttk.Label(form, text=key).grid(row=row, column=0, sticky='w', pady=6)
        ttk.Entry(form, textvariable=fields[key], width=65).grid(row=row, column=1, padx=8)
        def choose(k=key):
            value = filedialog.askdirectory(parent=window) if k.endswith('_root') else filedialog.askopenfilename(parent=window)
            if value:
                fields[k].set(value)
        ttk.Button(form, text='選擇', command=choose).grid(row=row, column=2)
    status = ttk.Label(form, text='檢查結果也會顯示在啟動終端；檢查期間請保持視窗開啟。')
    status.grid(row=7, column=0, columnspan=3, pady=8)
    state = {'busy': False}
    def save():
        if state['busy']:
            return
        state['busy'] = True
        button.config(state='disabled')
        status.config(text='正在檢查檔案與 GPU…')
        settings = {key: value.get() for key, value in fields.items()}
        settings['pem_batch_size'] = 2
        import queue
        result = queue.Queue()
        def work():
            try:
                checked_settings(settings, destination)
                result.put(None)
            except Exception as exc:
                result.put(str(exc))
        def poll():
            if result.empty():
                window.after(100, poll)
                return
            error = result.get()
            state['busy'] = False
            button.config(state='normal')
            status.config(text=error or '檢查通過，設定已儲存。')
            if not error:
                messagebox.showinfo('完成', '重新啟動 Run_Pipeline.sh，即可使用此環境。', parent=window)
        threading.Thread(target=work, daemon=True).start()
        window.after(100, poll)
    button = ttk.Button(form, text='GPU 檢查並儲存', command=save)
    button.grid(row=8, column=0, columnspan=3, pady=10)
    window.protocol('WM_DELETE_WINDOW', lambda: None if state['busy'] else window.destroy())
    window.mainloop()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    run = modes.add_parser('run', help='Open desktop UI or run one job without a desktop')
    run.add_argument('--settings', type=Path, default=ROOT / 'settings.local.json')
    inputs = run.add_mutually_exclusive_group()
    inputs.add_argument('--config', type=Path)
    inputs.add_argument('--input-dir', type=Path, help='Folder with rgb.png, depth.png/npy and camera.json')
    run.add_argument('--box', type=float, nargs=4, metavar=('X1','Y1','X2','Y2'))
    run.add_argument('--mask', type=Path)
    run.add_argument('--reference', type=Path, nargs='+', help='Target-object modeling RGB images, separate from scene RGB-D')
    run.add_argument('--size-mm', type=float, help='Measured longest bounding-box edge; otherwise depth fitting')
    run.add_argument('--check', action='store_true')
    run.add_argument('--prepare-only', action='store_true')
    run.add_argument('--output', type=Path)
    run.add_argument('--doctor', action='store_true')
    setup = modes.add_parser('setup', help='Prepare both environments and verify the GPU')
    setup.add_argument('--preflight', action='store_true', help='Read-only prerequisite check; no downloads')
    setup.add_argument('--runtime-root', type=Path, default=ROOT / 'third_party/linux')
    setup.add_argument('--conda', help='Conda executable (or CONDA_EXE/PATH)')
    setup.add_argument('--settings', type=Path, default=ROOT / 'settings.local.json')
    configure = modes.add_parser('configure', help='Register existing Linux environments; no installation')
    configure.add_argument('--settings', type=Path, default=ROOT / 'settings.local.json')
    configure.add_argument('--gui', action='store_true')
    for key in KEYS:
        configure.add_argument('--' + key.replace('_', '-'))
    args = parser.parse_args(argv)
    if sys.platform != 'linux':
        parser.error('These .sh entries require Linux. On Windows use Run_Pipeline.cmd / Setup_Pipeline.cmd.')
    if args.mode == 'setup':
        from linux.install import install, preflight
        conda = preflight(args.conda, args.runtime_root)
        if not args.preflight:
            install(args.runtime_root.expanduser().resolve(), conda, args.settings.resolve())
        return 0
    if args.mode == 'configure':
        if args.gui:
            configure_gui(args.settings.resolve())
        else:
            settings = {key: getattr(args, key) for key in KEYS}
            if not all(settings.values()):
                parser.error('Specify all five environment paths, or use configure --gui. See docs/LINUX.md.')
            settings['pem_batch_size'] = 2
            checked_settings(settings, args.settings)
        return 0
    if not args.settings.is_file():
        raise ValueError('First run: bash Setup_Pipeline.sh (see docs/LINUX.md). Missing ' + str(args.settings))
    if (args.box or args.mask or args.reference or args.size_mm is not None) and not args.input_dir:
        parser.error('--box, --mask, --reference and --size-mm require --input-dir')
    settings = load_settings(args.settings.resolve())
    env = model_environment(settings['sam6d_python'])
    env['PYTHONPATH'] = str(INTERNAL)
    env['PYTHONIOENCODING'] = 'utf-8'
    if args.doctor:
        command = [str(INTERNAL / 'scripts/doctor.py'), '--settings', str(args.settings.resolve())]
    elif args.input_dir:
        command = [str(INTERNAL / 'linux/job.py'), '--settings', str(args.settings.resolve()),
                   '--input-dir', str(args.input_dir.resolve())]
        if args.box:
            command += ['--box'] + list(map(str, args.box))
        if args.mask:
            command += ['--mask', str(args.mask.resolve())]
        if args.reference:
            command += ['--reference'] + [str(path.resolve()) for path in args.reference]
        if args.size_mm is not None:
            command += ['--size-mm', str(args.size_mm)]
        if args.check:
            command.append('--check')
        if args.prepare_only:
            command.append('--prepare-only')
        if args.output:
            command += ['--output', str(args.output.resolve())]
    elif args.config:
        command = [str(INTERNAL / 'run_pipeline.py'), '--settings', str(args.settings.resolve()),
                   '--config', str(args.config.resolve())]
        for key in ('check', 'prepare_only'):
            if getattr(args, key):
                command.append('--' + key.replace('_', '-'))
        if args.output:
            command += ['--output', str(args.output.resolve())]
    else:
        if args.check or args.prepare_only or args.output:
            parser.error('--check, --prepare-only and --output require --config')
        if not os.environ.get('DISPLAY') and not os.environ.get('WAYLAND_DISPLAY'):
            raise ValueError('No desktop display. Use bash Run_Pipeline.sh --config examples/mug/job.json, or run from a Linux desktop.')
        if args.settings.resolve() != ROOT / 'settings.local.json':
            parser.error('Desktop UI uses settings.local.json; --settings is supported for CLI jobs.')
        command = [str(INTERNAL / 'app.py')]
    return subprocess.call([settings['sam6d_python'], '-u'] + command, cwd=ROOT, env=env)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as exc:
        print('FR3: ' + str(exc), file=sys.stderr)
        sys.exit(1)
