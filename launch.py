"""Start BLUMOTEL: update from GitHub first (if update.json names a repo), then open the app.

The shortcuts / BLUMOTEL.app / BLUMOTEL.bat all run this file. If an update is found, a small "Updating BLUMOTEL"
window shows while it downloads, Python packages are re-installed if requirements.txt changed, and BLUMOTEL then
restarts itself so the new code runs. No internet? It just opens the installed version.
Skip the check with:  python launch.py --no-update   (or set BLUMOTEL_NO_UPDATE=1).
"""
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def pip_install() -> bool:
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q",
                            "-r", str(HERE / "requirements.txt")], creationflags=NO_WINDOW, timeout=900)
        return r.returncode == 0
    except Exception:
        return False


def update_with_window():
    """Run the update in a thread; show a small status window only if something is actually being downloaded."""
    from blumotel import updater
    msgs: "queue.Queue[str]" = queue.Queue()
    box = {}

    def work():
        r = updater.check_and_update(HERE, progress=msgs.put)
        if r.status == "updated" and r.deps_changed:
            msgs.put("Installing updated Python packages...")
            pip_install()
        box["result"] = r

    t = threading.Thread(target=work, daemon=True)
    t.start()
    try:
        import tkinter as tk
    except Exception:
        t.join()
        return box.get("result")
    root = tk.Tk()
    root.withdraw()
    root.title("BLUMOTEL")
    root.configure(bg="#0B0B12")
    root.resizable(False, False)
    lab = tk.Label(root, text="", bg="#0B0B12", fg="#FFFFFF", font=("Segoe UI", 12), padx=36, pady=26)
    lab.pack()

    def poll():
        try:
            while True:
                m = msgs.get_nowait()
                if not m.startswith("Checking"):
                    lab.configure(text="Updating BLUMOTEL\n" + m)
                    if root.state() == "withdrawn":
                        root.update_idletasks()
                        x = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
                        y = (root.winfo_screenheight() - root.winfo_reqheight()) // 3
                        root.geometry(f"+{x}+{y}")
                        root.deiconify()
        except queue.Empty:
            pass
        if t.is_alive():
            root.after(100, poll)
        else:
            root.destroy()

    root.after(50, poll)
    root.mainloop()
    t.join()
    return box.get("result")


def main() -> int:
    skip = "--no-update" in sys.argv or os.environ.get("BLUMOTEL_NO_UPDATE") == "1"
    if not skip:
        try:
            result = update_with_window()
        except Exception:
            result = None
        if result is not None and result.status == "updated":
            # start again with the new code (this file may have changed too), without checking a second time
            subprocess.Popen([sys.executable, str(HERE / "launch.py"), "--no-update"], cwd=str(HERE),
                             creationflags=NO_WINDOW)
            return 0
    os.chdir(HERE)
    import blumotel_app
    return blumotel_app.main()


if __name__ == "__main__":
    sys.exit(main())
