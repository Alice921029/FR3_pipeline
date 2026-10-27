"""Construct the actual desktop on Linux/Xvfb or Windows; never start model jobs."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import App
from linux.entry import configure_gui

window = tk.Tk()
window.withdraw()
app = App(window)
app.load_example()
window.update_idletasks()
assert app.job()['query']['target_box'] == [208, 130, 436, 346]
window.destroy()
with tempfile.TemporaryDirectory() as temporary:
    def inspect_and_close(dialog):
        dialog.update_idletasks()
        assert len(dialog.winfo_children()) > 0
        dialog.destroy()
    with patch.object(tk.Tk, 'mainloop', inspect_and_close):
        configure_gui(Path(temporary) / 'settings.local.json')
print('Desktop construction and example load passed; no inference performed.')
