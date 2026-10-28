"""Desktop file-based pipeline UI; never imports both GPU stacks in this process."""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk
from fr3.runtime import open_path

ROOT = Path(__file__).resolve().parents[1]
CODE = Path(__file__).resolve().parent


class App:
    def __init__(self, window):
        self.window = window
        window.title("FR3_pipeline | RGB-D → TRELLIS → SAM-6D")
        window.geometry("1000x880")
        self.refs, self.masks, self.target_box = [], [], None
        self.events, self.running, self.latest = queue.Queue(), False, None
        self.automatic = tk.BooleanVar(value=True)
        self.fields = {key: tk.StringVar(value=value) for key, value in (
            ("name", "my_object"), ("rgb", ""), ("depth", ""), ("camera", ""), ("mask", ""),
            ("existing_mesh", ""), ("size_mm", ""), ("axis", "longest"), ("method", "depth_fit"))}
        main = ttk.Frame(window, padding=16)
        main.pack(fill="both", expand=True)
        ttk.Label(main, text="FR3_pipeline｜物體 RGB 建模 → 場景自動比對 → 尺度校正 → SAM6D", font=("Microsoft JhengHei", 13)).pack(anchor="w")
        toolbar = ttk.Frame(main)
        toolbar.pack(fill='x', pady=8)
        ttk.Button(toolbar, text='匯入 RGB-D 資料夾', command=self.import_folder).pack(side='left')
        ttk.Button(toolbar, text='載入範例', command=self.load_example).pack(side='left', padx=8)
        ttk.Button(toolbar, text='首次設定／環境設定', command=self.configure).pack(side='left', padx=8)
        ttk.Button(toolbar, text='新手指南', command=lambda: open_path(ROOT / 'docs/QUICKSTART.md')).pack(side='left')
        ttk.Label(main, text='準備單一目標物的建模照片，以及含有該物體的場景 RGB、原始深度與相機參數。').pack(anchor='w')
        ttk.Checkbutton(main, text='自動尋找目標與校正尺度（不需框選、遮罩或輸入尺寸）',
                        variable=self.automatic, command=self.toggle_mode).pack(anchor='w', pady=6)
        ref = ttk.Frame(main)
        ref.pack(fill="x", pady=8)
        ttk.Button(ref, text="1. 選取物體建模 RGB（可多視角）", command=self.choose_refs).pack(side="left")
        self.ref_label = ttk.Label(ref, text="未選取")
        self.ref_label.pack(side="left", padx=10)
        self.ref_mask_button = ttk.Button(ref, text="參考遮罩（選用）", command=self.choose_masks)
        self.mask_label = ttk.Label(ref, text="0 張")
        self.use_scene_button = ttk.Button(ref, text='使用場景 RGB 建模', command=self.use_query_rgb)
        self.manual = ttk.LabelFrame(main, text='手動／既有模型模式（進階選用）', padding=8)
        form = ttk.Frame(main)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        for row, (key, title) in enumerate((
                ("name", "工作名稱（英數字）"), ("rgb", "2. 場景 RGB"), ("depth", "3. 對齊深度 PNG／NPY"),
                ("camera", "4. camera.json"))):
            ttk.Label(form, text=title).grid(row=row, column=0, sticky="w", pady=5)
            ttk.Entry(form, textvariable=self.fields[key]).grid(row=row, column=1, sticky="ew", padx=8)
            if key != "name":
                ttk.Button(form, text="選擇", command=lambda k=key: self.choose(k)).grid(row=row, column=2)
            if key == 'camera':
                ttk.Button(form, text='填寫相機參數', command=self.edit_camera).grid(row=row, column=3, padx=6)
        manual_form = ttk.Frame(self.manual)
        manual_form.pack(fill='x')
        manual_form.columnconfigure(1, weight=1)
        for row, (key, title) in enumerate((('mask', '場景目標遮罩'), ('existing_mesh', '既有模型（略過生成）'))):
            ttk.Label(manual_form, text=title).grid(row=row, column=0, sticky='w')
            ttk.Entry(manual_form, textvariable=self.fields[key]).grid(row=row, column=1, sticky='ew', padx=8)
            ttk.Button(manual_form, text='選擇', command=lambda k=key:self.choose(k)).grid(row=row, column=2)
        scale = ttk.LabelFrame(self.manual, text="尺度校正", padding=10)
        scale.pack(fill="x", pady=10)
        ttk.Radiobutton(scale, text="已知物體尺寸（mm）", variable=self.fields["method"], value="known_dimension").grid(row=0, column=0, sticky="w")
        ttk.Entry(scale, textvariable=self.fields["size_mm"], width=12).grid(row=0, column=1, padx=10)
        ttk.Combobox(scale, textvariable=self.fields["axis"], values=["longest", "x", "y", "z"], state="readonly", width=10).grid(row=0, column=2)
        ttk.Radiobutton(scale, text="RGB-D 估計（需遮罩或框選目標）", variable=self.fields["method"], value="depth_fit").grid(row=1, column=0, columnspan=2, sticky="w", pady=8)
        ttk.Button(scale, text="在 RGB 上框選目標", command=self.select_box).grid(row=1, column=2)
        self.box_label = ttk.Label(scale, text="未框選；可提供目標遮罩")
        self.box_label.grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Label(scale, text='已知尺寸的 longest 是模型包圍盒最大邊；請填實際量測值。').grid(row=3, column=0, columnspan=3, sticky='w', pady=4)
        self.manual_before = ttk.Label(main, text="深度須為光軸 Z、已對齊場景 RGB；物體照片可以是另一個視角。\n程式自動分割及比對目標，再估計 mesh 的毫米尺度；形狀差異或遮擋可能使檢查不通過。", foreground="#555555")
        self.manual_before.pack(anchor='w')
        buttons = ttk.Frame(main)
        buttons.pack(fill="x", pady=12)
        ttk.Button(buttons, text="載入設定", command=self.load).pack(side="left", padx=3)
        ttk.Button(buttons, text="儲存設定", command=self.save_dialog).pack(side="left", padx=3)
        ttk.Button(buttons, text="檢查輸入", command=lambda: self.start(check=True)).pack(side="left", padx=3)
        self.run_button = ttk.Button(buttons, text="執行完整流程", command=self.start)
        self.run_button.pack(side="left", padx=12)
        ttk.Button(buttons, text="開啟最近結果", command=self.open_result).pack(side="left", padx=3)
        ttk.Button(buttons, text='查看結果報告', command=self.open_report).pack(side='left', padx=3)
        self.stage = ttk.Label(main, text='尚未執行：先匯入 RGB-D 資料夾，或逐項選取檔案。')
        self.stage.pack(anchor='w', pady=4)
        self.log = tk.Text(main, height=18, wrap="word", font=("Consolas", 10))
        self.log.pack(fill="both", expand=True)
        self.log.insert("end", "自動模式只需物體建模 RGB＋場景 RGB／原始深度／相機參數。每次建立新的結果目錄。\n")
        window.after(100, self.poll)
        window.protocol("WM_DELETE_WINDOW", self.close)

    def import_folder(self):
        path = filedialog.askdirectory(title='選取包含 rgb.png、depth.png/npy、camera.json 的資料夾')
        if path:
            try:
                from fr3.jobs import discover_folder
                job = discover_folder(path)
                if self.automatic.get():
                    job['target_selection'] = {'mode':'automatic'}
                    if not job['reference_images']:
                        job['reference_images'] = self.refs
                self.apply_job(job, Path(path))
                self.stage.config(text='場景已載入；選擇物體建模 RGB 後，即可檢查輸入並自動執行。')
            except Exception as exc:
                messagebox.showerror('資料夾格式', str(exc))

    def use_query_rgb(self):
        path = self.fields['rgb'].get()
        if not path or not Path(path).is_file():
            messagebox.showinfo('先選取場景 RGB', '請先選擇下方「場景 RGB」，或匯入 RGB-D 資料夾。')
            return
        self.refs, self.masks = [path], []
        self.ref_label.config(text='使用場景 RGB（1 張）')
        self.mask_label.config(text='沿用框選目標')

    def load_example(self):
        from fr3.io import read_json
        path = ROOT / 'examples/mug/job.json'
        self.apply_job(read_json(path), path.parent)
        self.stage.config(text='馬克杯模擬範例已載入，可先檢查輸入，再執行完整流程。')

    def configure(self):
        if self.running:
            messagebox.showinfo('執行中', '請等待工作完成後再變更環境。')
            return
        if os.name == 'nt':
            command = ['powershell.exe', '-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File', str(CODE / 'windows/Configure.ps1')]
        else:
            command = [sys.executable, str(CODE / 'linux/entry.py'), 'configure', '--gui']
        subprocess.Popen(command, cwd=ROOT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def edit_camera(self):
        try:
            with Image.open(self.fields['rgb'].get()) as source:
                width, height = source.size
        except Exception:
            messagebox.showinfo('先選取場景 RGB', '先選擇 RGB，才能檢查相機參數是否符合畫面尺寸。')
            return
        dialog = tk.Toplevel(self.window)
        dialog.title('相機內參與深度單位（可重複使用）')
        form = ttk.Frame(dialog, padding=16)
        form.pack(fill='both', expand=True)
        ttk.Label(form, text='請填相機校正或相機 SDK 提供的值，程式不會從照片猜測。\n使用對齊、去畸變後的內參；目前 RGB：%d × %d 像素。' % (width, height)).grid(row=0, column=0, columnspan=2, sticky='w', pady=8)
        initial = {}
        try:
            from fr3.io import read_json
            existing = read_json(self.fields['camera'].get())
            k = existing['cam_K']
            if isinstance(k[0], list):
                k = [v for row in k for v in row]
            initial = dict(fx=k[0], fy=k[4], cx=k[2], cy=k[5], depth_scale=existing['depth_scale'])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        variables = {}
        for row, (key, label) in enumerate([('fx','fx（像素）'), ('fy','fy（像素）'), ('cx','cx（像素）'), ('cy','cy（像素）'), ('depth_scale','每格原始深度代表幾毫米')], 1):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky='w', pady=4)
            variables[key] = tk.StringVar(value=str(initial.get(key, '1' if key == 'depth_scale' else '')))
            ttk.Entry(form, textvariable=variables[key], width=24).grid(row=row, column=1, padx=10)
        ttk.Label(form, text='例：原始值單位 mm → 填 1；單位 m → 填 1000。\n不要把深度預覽圖或偽彩色圖當成原始深度。').grid(row=6, column=0, columnspan=2, sticky='w', pady=8)
        aligned = tk.BooleanVar(value=False)
        ttk.Checkbutton(form, variable=aligned, text='RGB 與深度已完成像素對齊，以上內參屬於對齊後畫面').grid(row=7, column=0, columnspan=2, sticky='w')

        def save():
            if not aligned.get():
                messagebox.showinfo('確認資料來源', '請先確認 RGB／深度對齊與相機內參來源，再勾選上方選項。', parent=dialog)
                return
            try:
                from fr3.jobs import camera_info
                from fr3.io import write_json
                info = camera_info(*(variables[key].get() for key in ('fx','fy','cx','cy','depth_scale')), width, height)
                path = filedialog.asksaveasfilename(parent=dialog, initialdir=str(Path(self.fields['rgb'].get()).parent), initialfile='camera.json', defaultextension='.json')
                if path:
                    write_json(path, info)
                    self.fields['camera'].set(path)
                    dialog.destroy()
            except Exception as exc:
                messagebox.showerror('相機參數有誤', str(exc), parent=dialog)

        ttk.Button(form, text='儲存並使用此相機設定', command=save).grid(row=8, column=0, columnspan=2, pady=12)

    def choose(self, key):
        path = filedialog.askopenfilename()
        if path:
            self.fields[key].set(path)
            if key == "rgb":
                self.target_box = None
                self.box_label.config(text="未框選；RGB 已更換")

    def choose_refs(self):
        paths = filedialog.askopenfilenames(filetypes=[("Images", "*.png *.jpg *.jpeg *.webp"), ("All", "*.*")])
        if paths:
            self.refs = list(paths)
            self.ref_label.config(text="%d 張" % len(paths))
            self.masks = []
            self.mask_label.config(text="0 張")

    def choose_masks(self):
        paths = filedialog.askopenfilenames(filetypes=[("Masks", "*.png"), ("All", "*.*")])
        if paths:
            self.masks = list(paths)
            self.mask_label.config(text="%d 張（依檔名排序配對）" % len(paths))

    def select_box(self):
        try:
            with Image.open(self.fields["rgb"].get()) as source:
                image = source.convert("RGB")
        except Exception as exc:
            messagebox.showerror("先選取場景 RGB", str(exc))
            return
        dialog = tk.Toplevel(self.window)
        dialog.title("拖曳框住一個目標物件，再按使用此框")
        ratio = min(1.0, 850 / image.width, 580 / image.height)
        photo = ImageTk.PhotoImage(image.resize((round(image.width * ratio), round(image.height * ratio))))
        canvas = tk.Canvas(dialog, width=photo.width(), height=photo.height(), cursor="cross")
        canvas.pack()
        canvas.create_image(0, 0, anchor="nw", image=photo)
        canvas.photo = photo
        state = {}

        def down(event):
            canvas.delete("box")
            state["start"] = (event.x, event.y)

        def move(event):
            if "start" in state:
                canvas.delete("box")
                canvas.create_rectangle(*state["start"], event.x, event.y, outline="lime", width=2, tags="box")
                x, y = state["start"]
                state["box"] = [max(0, min(x, event.x) / ratio), max(0, min(y, event.y) / ratio),
                                min(image.width, max(x, event.x) / ratio), min(image.height, max(y, event.y) / ratio)]

        def accept():
            box = state.get("box")
            if box and box[2] - box[0] > 3 and box[3] - box[1] > 3:
                self.target_box = box
                self.fields["mask"].set("")
                self.box_label.config(text="目標框：" + str([round(x) for x in box]))
                dialog.destroy()

        canvas.bind("<ButtonPress-1>", down)
        canvas.bind("<B1-Motion>", move)
        ttk.Button(dialog, text="使用此框（以 SAM 產生遮罩）", command=accept).pack(pady=8)

    def job(self):
        from fr3.jobs import make_job
        fields = {key: value.get() for key, value in self.fields.items()}
        if self.automatic.get():
            if not self.refs:
                raise ValueError('請選擇單一目標物的建模 RGB，場景 RGB-D 用於尋找該物體及校正尺度。')
            fields.update(method='depth_fit', mask='', existing_mesh='')
        job = make_job(fields, self.refs, self.masks, None if self.automatic.get() else self.target_box)
        job['target_selection'] = {'mode':'automatic' if self.automatic.get() else 'manual'}
        return job

    def toggle_mode(self):
        if self.automatic.get():
            self.manual.pack_forget()
            self.use_scene_button.pack_forget()
            self.ref_mask_button.pack_forget()
            self.mask_label.pack_forget()
        else:
            self.manual.pack(fill='x', pady=6, before=self.manual_before)
            self.ref_mask_button.pack(side='left')
            self.mask_label.pack(side='left', padx=8)
            self.use_scene_button.pack(side='left', padx=8)

    def save_dialog(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile="my_object.local.json")
        if path:
            try:
                Path(path).write_text(json.dumps(self.job(), ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception as exc:
                messagebox.showerror("設定錯誤", str(exc))

    def load(self):
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            from fr3.io import read_json
            self.apply_job(read_json(path), Path(path).parent)
        except Exception as exc:
            messagebox.showerror("讀取失敗", str(exc))

    def apply_job(self, job, base):
        from fr3.io import file_path
        self.fields['name'].set(job['name'])
        for key in ('rgb','depth','camera','mask'):
            self.fields[key].set(str(file_path(job['query'][key], base)) if job['query'].get(key) else '')
        self.fields['existing_mesh'].set(str(file_path(job['existing_mesh'], base)) if job.get('existing_mesh') else '')
        for key, fallback in (('method','depth_fit'),('axis','longest'),('size_mm','')):
            self.fields[key].set(job['scale'].get(key, fallback))
        self.refs = [str(file_path(p, base)) for p in job.get('reference_images', [])]
        self.masks = [str(file_path(p, base)) for p in job.get('reference_masks', [])]
        self.ref_label.config(text='%d 張' % len(self.refs))
        self.mask_label.config(text='%d 張' % len(self.masks))
        self.target_box = job['query'].get('target_box')
        self.box_label.config(text='目標框：' + str(self.target_box))
        mode = job.get('target_selection', {}).get('mode')
        self.automatic.set(mode == 'automatic' if mode else not (job['query'].get('mask') or self.target_box or job['scale'].get('method') == 'known_dimension'))
        self.toggle_mode()

    def start(self, check=False):
        if self.running:
            return
        try:
            config = ROOT / "gui_job.local.json"
            job = self.job()
            if any(not job['query'].get(key) for key in ('rgb','depth','camera')):
                raise ValueError('請先匯入資料夾，或選擇場景 RGB、原始深度及相機參數。')
            from fr3.io import load_query
            load_query(job['query'])
            if not self.automatic.get() and job['scale']['method'] == 'depth_fit' and not job['query'].get('mask') and not self.target_box:
                raise ValueError('RGB-D 尺度估計需要目標範圍：請先按「在 RGB 上框選目標」，或選擇目標遮罩。')
            config.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("設定錯誤", str(exc))
            return
        self.running = True
        self.run_button.config(state="disabled")
        self.stage.config(text='檢查輸入中（不執行模型）…' if check else '流程啟動中…')

        def work():
            try:
                command = [sys.executable, "-u", str(CODE / "run_pipeline.py"), "--config", str(config)]
                if check:
                    command.append("--check")
                proc = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                for line in proc.stdout:
                    self.events.put(("log", line))
                    if line.startswith("OUTPUT "):
                        self.events.put(("output", line[7:].strip()))
                self.events.put(("checked" if check else "done", proc.wait()))
            except Exception as exc:
                self.events.put(("log", str(exc) + "\n"))
                self.events.put(("done", 1))

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == "log":
                self.log.insert("end", value)
                self.log.see("end")
                if value.startswith('START '):
                    labels = {'reference_foreground':'SAM 自動處理建模照片前景', 'target_mask':'產生目標遮罩', 'trellis':'Trellis 生成模型', 'bootstrap_templates':'建立無尺度外觀模板', 'auto_target':'SAM6D 自動分割與目標比對', 'auto_scale':'自動選定目標並校正尺度', 'scale':'校正模型尺度', 'templates':'建立毫米模板', 'segment':'SAM6D 分割', 'pose':'SAM6D 估計姿態', 'validate_pose':'檢查姿態與深度'}
                    stage = value[6:].strip()
                    self.stage.config(text='執行中：' + labels.get(stage, stage))
            elif kind == "output":
                self.latest = value
            else:
                self.running = False
                self.run_button.config(state="normal")
                message = ('輸入檢查通過；尚未執行模型。' if kind == 'checked' else '流程完成；可按「查看結果報告」。') if value == 0 else '流程未完成；請查看錯誤或結果報告。'
                self.stage.config(text=message)
                self.log.insert("end", '\n' + message + '\n')
                self.log.see("end")
        self.window.after(100, self.poll)

    def open_report(self):
        try:
            from fr3.io import read_json
            folder = Path(self.latest or read_json(ROOT / 'runs/latest_success.json')['output'])
            report = folder / 'report.html'
            if not report.is_file():
                from fr3.report import write_report
                write_report(folder)
            open_path(report)
        except (OSError, KeyError, ValueError):
            messagebox.showinfo('尚無結果報告', '先執行一次流程；報告也會保存在該次結果資料夾。')

    def open_result(self):
        if self.latest:
            open_path(self.latest)
        else:
            try:
                from fr3.io import read_json
                open_path(read_json(ROOT / "runs/latest_success.json")["output"])
            except (OSError, KeyError):
                messagebox.showinfo("尚無結果", "先執行完整流程。")

    def close(self):
        if self.running:
            messagebox.showinfo("流程執行中", "請等待工作完成後再關閉視窗。")
        else:
            self.window.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
