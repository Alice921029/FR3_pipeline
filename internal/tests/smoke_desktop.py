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
assert app.job()['target_selection']['mode'] == 'automatic'
assert app.job()['query']['target_box'] is None
assert app.job()['query']['mask'] is None
assert not app.manual.winfo_manager()
app.automatic.set(False)
app.toggle_mode()
window.update_idletasks()
assert app.manual.winfo_manager() == 'pack'
app.target_box = [1, 1, 20, 20]
app.fields['mask'].set('old_scene_mask.png')
app.automatic.set(True)
app.toggle_mode()
assert not app.manual.winfo_manager()
assert app.job()['query']['mask'] is None
assert app.job()['query']['target_box'] is None
window.destroy()
with tempfile.TemporaryDirectory() as temporary:
    def inspect_and_close(dialog):
        dialog.update_idletasks()
        assert len(dialog.winfo_children()) > 0
        dialog.destroy()
    with patch.object(tk.Tk, 'mainloop', inspect_and_close):
        configure_gui(Path(temporary) / 'settings.local.json')
print('Desktop construction and example load passed; no inference performed.')
