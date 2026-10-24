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

ROOT = Path(__file__).resolve().parent


class App:
    def __init__(self, window):
        self.window = window
        window.title("FR3_pipeline | RGB-D → TRELLIS → SAM-6D")
        window.geometry("960x790")
        self.refs, self.masks, self.target_box = [], [], None
        self.events, self.running, self.latest = queue.Queue(), False, None
        self.fields = {key: tk.StringVar(value=value) for key, value in (
            ("name", "my_object"), ("rgb", ""), ("depth", ""), ("camera", ""), ("mask", ""),
            ("existing_mesh", ""), ("size_mm", "120"), ("axis", "longest"), ("method", "known_dimension"))}
        main = ttk.Frame(window, padding=16)
        main.pack(fill="both", expand=True)
        ttk.Label(main, text="選取同一物件的參考 RGB／RGBA，再指定要辨識的 RGB-D 畫面。", font=("Microsoft JhengHei", 12)).pack(anchor="w")
        ref = ttk.Frame(main)
        ref.pack(fill="x", pady=8)
        ttk.Button(ref, text="1. 選取參考影像（可多張）", command=self.choose_refs).pack(side="left")
        self.ref_label = ttk.Label(ref, text="未選取")
        self.ref_label.pack(side="left", padx=10)
        ttk.Button(ref, text="參考遮罩（選用）", command=self.choose_masks).pack(side="left")
        self.mask_label = ttk.Label(ref, text="0 張")
        self.mask_label.pack(side="left", padx=8)
        form = ttk.Frame(main)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)
        for row, (key, title) in enumerate((
                ("name", "工作名稱（英數字）"), ("rgb", "2. 場景 RGB"), ("depth", "3. 對齊深度 PNG／NPY"),
                ("camera", "4. camera.json"), ("mask", "目標遮罩（選用）"), ("existing_mesh", "既有模型（選用，略過生成）"))):
            ttk.Label(form, text=title).grid(row=row, column=0, sticky="w", pady=5)
            ttk.Entry(form, textvariable=self.fields[key]).grid(row=row, column=1, sticky="ew", padx=8)
            if key != "name":
                ttk.Button(form, text="選擇", command=lambda k=key: self.choose(k)).grid(row=row, column=2)
        scale = ttk.LabelFrame(main, text="5. 尺度校正", padding=10)
        scale.pack(fill="x", pady=10)
        ttk.Radiobutton(scale, text="已知物體尺寸（mm）", variable=self.fields["method"], value="known_dimension").grid(row=0, column=0, sticky="w")
        ttk.Entry(scale, textvariable=self.fields["size_mm"], width=12).grid(row=0, column=1, padx=10)
        ttk.Combobox(scale, textvariable=self.fields["axis"], values=["longest", "x", "y", "z"], state="readonly", width=10).grid(row=0, column=2)
        ttk.Radiobutton(scale, text="RGB-D 估計（需遮罩或框選目標）", variable=self.fields["method"], value="depth_fit").grid(row=1, column=0, columnspan=2, sticky="w", pady=8)
        ttk.Button(scale, text="在 RGB 上框選目標", command=self.select_box).grid(row=1, column=2)
        self.box_label = ttk.Label(scale, text="未框選；可提供目標遮罩")
        self.box_label.grid(row=2, column=0, columnspan=3, sticky="w")
        ttk.Label(main, text="RGB 本身沒有實際尺度；深度須為光軸 Z、已對齊 RGB。Trellis 輸出為網格模型。\nRGB-D 尺度是估計值；遮擋、背景混入及生成形狀差異可能使校正失敗。", foreground="#555555").pack(anchor="w")
        buttons = ttk.Frame(main)
        buttons.pack(fill="x", pady=12)
        ttk.Button(buttons, text="載入設定", command=self.load).pack(side="left", padx=3)
        ttk.Button(buttons, text="儲存設定", command=self.save_dialog).pack(side="left", padx=3)
        ttk.Button(buttons, text="檢查輸入", command=lambda: self.start(check=True)).pack(side="left", padx=3)
        self.run_button = ttk.Button(buttons, text="6. 執行完整流程", command=self.start)
        self.run_button.pack(side="left", padx=12)
        ttk.Button(buttons, text="開啟最近結果", command=self.open_result).pack(side="left", padx=3)
        self.log = tk.Text(main, height=18, wrap="word", font=("Consolas", 10))
        self.log.pack(fill="both", expand=True)
        self.log.insert("end", "每次建立新的結果目錄；完成後查看 pose_overlay.png、pose.json 與 scale_report.json。\n")
        window.after(100, self.poll)
        window.protocol("WM_DELETE_WINDOW", self.close)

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
        return {"name": self.fields["name"].get().strip(), "reference_images": sorted(self.refs),
                "reference_masks": sorted(self.masks), "existing_mesh": self.fields["existing_mesh"].get() or None,
                "query": {**{k: self.fields[k].get() or None for k in ("rgb", "depth", "camera", "mask")}, "target_box": self.target_box},
                "scale": {"method": self.fields["method"].get(), "axis": self.fields["axis"].get(), "size_mm": float(self.fields["size_mm"].get())},
                "trellis": {"seed": 42, "steps": max(12, len(self.refs))}}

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
            from fr3.io import read_json, file_path
            job = read_json(path)
            base = Path(path).parent
            for k in ("name",):
                self.fields[k].set(job[k])
            for k in ("rgb", "depth", "camera", "mask"):
                self.fields[k].set(str(file_path(job["query"][k], base)) if job["query"].get(k) else "")
            self.fields["existing_mesh"].set(str(file_path(job["existing_mesh"], base)) if job.get("existing_mesh") else "")
            for k in ("method", "axis", "size_mm"):
                self.fields[k].set(job["scale"].get(k, {"axis": "longest", "size_mm": 120}.get(k)))
            self.refs = [str(file_path(p, base)) for p in job.get("reference_images", [])]
            self.masks = [str(file_path(p, base)) for p in job.get("reference_masks", [])]
            self.ref_label.config(text="%d 張" % len(self.refs))
            self.mask_label.config(text="%d 張" % len(self.masks))
            self.target_box = job["query"].get("target_box")
            self.box_label.config(text="目標框：" + str(self.target_box))
        except Exception as exc:
            messagebox.showerror("讀取失敗", str(exc))

    def start(self, check=False):
        if self.running:
            return
        try:
            config = ROOT / "gui_job.local.json"
            config.write_text(json.dumps(self.job(), ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            messagebox.showerror("設定錯誤", str(exc))
            return
        self.running = True
        self.run_button.config(state="disabled")

        def work():
            try:
                command = [sys.executable, "-u", str(ROOT / "run_pipeline.py"), "--config", str(config)]
                if check:
                    command.append("--check")
                proc = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                for line in proc.stdout:
                    self.events.put(("log", line))
                    if line.startswith("OUTPUT "):
                        self.events.put(("output", line[7:].strip()))
                self.events.put(("done", proc.wait()))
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
            elif kind == "output":
                self.latest = value
            else:
                self.running = False
                self.run_button.config(state="normal")
                self.log.insert("end", "\n完成。\n" if value == 0 else "\n執行失敗；請查看上方錯誤與該次結果目錄日誌。\n")
                self.log.see("end")
        self.window.after(100, self.poll)

    def open_result(self):
        if self.latest:
            os.startfile(self.latest)
        else:
            try:
                from fr3.io import read_json
                os.startfile(read_json(ROOT / "runs/latest_success.json")["output"])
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
