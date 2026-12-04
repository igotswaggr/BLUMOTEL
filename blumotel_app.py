"""BLUMOTEL app entry point. Normally started by launch.py (via the BLUMOTEL shortcut, BLUMOTEL.bat or BLUMOTEL.app)."""
import sys
import traceback


def _enable_dpi_awareness():
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> int:
    _enable_dpi_awareness()
    try:
        from blumotel import fonts
        from blumotel.config import migrate_legacy_settings
        migrate_legacy_settings()
        fonts.register_fonts()
        import tkinter as tk
        from blumotel.app import App
        root = tk.Tk()
        App(root)
        root.mainloop()
        return 0
    except Exception:
        # A windowed EXE has no console, so write the error to a log file the user can send.
        text = traceback.format_exc()
        try:
            from blumotel.config import app_data_dir
            d = app_data_dir()
            d.mkdir(parents=True, exist_ok=True)
            (d / "error.log").write_text(text, encoding="utf-8")
            where = f"\n\nDetails were saved to:\n{d / 'error.log'}"
        except Exception:
            where = ""
        try:
            from tkinter import messagebox
            messagebox.showerror("BLUMOTEL could not start", text.splitlines()[-1] + where)
        except Exception:
            print(text, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
