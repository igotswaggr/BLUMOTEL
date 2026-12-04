"""Runs only where a genuine Tk and display exist (a normal Windows install). Skipped otherwise."""
import unittest
try:
    import tkinter as tk
    _r = tk.Tk(); _r.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "real Tk/display not available")
class RealTkTests(unittest.TestCase):
    def test_app_starts_repaints_and_resizes(self):
        import tempfile
        from pathlib import Path
        from blumotel.app import App
        from blumotel.config import Preferences
        from blumotel.themes import PALETTE_NAMES, MODES, build_theme, contrast_ratio
        root = tk.Tk()
        app = App(root, prefs=Preferences(Path(tempfile.mkdtemp())), env={})
        root.update()
        for p in PALETTE_NAMES:
            for m in MODES:
                app.palette_var.set(p); app.mode_var.set(m); app.on_palette(); root.update()
                self.assertEqual(root.cget("bg").lower(), app.theme.bg.lower())
        for w, h in ((800, 640), (1000, 700), (1400, 900)):
            root.geometry(f"{w}x{h}"); root.update(); app._relayout(force=True); root.update()
            self.assertGreater(app.status_bar.winfo_ismapped(), 0)
            self.assertLessEqual(app.status_bar.winfo_rooty() + app.status_bar.winfo_height(), root.winfo_rooty() + root.winfo_height() + 2)
            # Export MP4 is on screen, or the card area scrolls so it can be reached
            eb = app.export_btn
            bottom = eb.winfo_rooty() + eb.winfo_height()
            area = app.main_area.canvas
            self.assertTrue(bottom <= area.winfo_rooty() + area.winfo_height() + 2 or app.main_area.scrollable, (w, h))
            for e in (app.url_entry,):                                                   # text boxes stay compact
                self.assertLess(e.winfo_reqheight(), 60, (w, h))
            for c in (app.yt_card, app.clip_card, app.cap_card, app.spotify_card):     # no card is cut off
                need = c.body.winfo_reqwidth() + 2 * c.pad + c.extra_w
                self.assertGreaterEqual(c.winfo_width() + 1, need, (w, h, c.badge.title))
        # switching palette must never change how much room each card needs (the old "YouTube card grows" bug)
        root.geometry("1400x900"); root.update(); app._relayout(force=True); root.update()
        def sizes(): return [(c.body.winfo_reqwidth(), c.body.winfo_reqheight()) for c in (app.yt_card, app.clip_card, app.cap_card, app.spotify_card)]
        base = sizes()
        for p in PALETTE_NAMES:
            app.palette_var.set(p); app.on_palette(); root.update(); root.update_idletasks()
            self.assertEqual(sizes(), base, p)
        # Rainbow palette animates, the colour picker opens, palette fade completes (real Tk event loop)
        app.palette_var.set("Rainbow"); app.on_palette()
        for _ in range(30): root.update(); root.after(20); root.update_idletasks()
        self.assertTrue(app.theme.rainbow)
        from blumotel.palette_editor import PaletteEditor
        ed = PaletteEditor(app, None, [], lambda *a: None); root.update()
        ed.open_picker("accent"); root.update(); ed.picker.set_hex("#336699"); root.update()
        self.assertEqual(ed.vars["accent"].get(), "#336699"); ed.picker.close(); ed.top.destroy()
        app.palette_var.set("Sea Glass"); app.on_palette()
        for _ in range(60):
            root.update(); root.after(15)
        self.assertEqual(app.theme.bg, build_theme("Sea Glass", app.theme.dark).bg)
        root.destroy()


if __name__ == "__main__":
    unittest.main()
