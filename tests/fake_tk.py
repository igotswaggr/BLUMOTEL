"""A minimal *recording* stand-in for tkinter so the UI code can be constructed and exercised
on machines without Tk (CI, this build sandbox). It is NOT a renderer: it proves the code paths run
and records colours / grid placement, but it cannot prove how real Tk draws anything.

Use:  from tests import fake_tk; fake_tk.install()   (before importing blumotel.app)
"""
from __future__ import annotations

import sys
import types


class TclError(Exception):
    pass


class _Var:
    def __init__(self, master=None, value=None, name=None):
        self._v = value
        self._traces = []

    def get(self):
        return self._v

    def set(self, v):
        self._v = v
        for cb in list(self._traces):
            cb()

    def trace_add(self, mode, cb):
        self._traces.append(lambda: cb("", "", "write"))


class StringVar(_Var):
    def __init__(self, master=None, value="", name=None):
        super().__init__(master, str(value))

    def get(self):
        return str(self._v)


class DoubleVar(_Var):
    def __init__(self, master=None, value=0.0, name=None):
        super().__init__(master, float(value))

    def get(self):
        return float(self._v)


class BooleanVar(_Var):
    pass


class _TkProxy:
    """Stands for ``widget.tk`` (tk.eval / tk.call)."""
    calls: list = []

    def eval(self, *a):
        return ".popdown"

    def call(self, *a):
        _TkProxy.calls.append(a)
        return None


_ALL_WIDGETS = []


class Widget:
    def __init__(self, master=None, **kw):
        self.master = master
        self._cfg = dict(kw)
        self._children = []
        self._grid = None
        self._grid_children = []
        self._bindings = {}
        self._state = set()
        self.tk = _TkProxy()
        self._w = f".w{len(_ALL_WIDGETS)}"
        _ALL_WIDGETS.append(self)
        if master is not None and hasattr(master, "_children"):
            master._children.append(self)

    # ---- config
    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
        self._cfg.update(kw)
        return None

    config = configure

    def cget(self, key):
        return self._cfg.get(key, 0)

    def __getitem__(self, key):
        return self.cget(key)

    # ---- geometry
    def _record_grid(self, kw):
        self._grid = {k: v for k, v in {**(self._grid or {}), **kw}.items() if k != "_removed"}   # grid() re-shows a grid_remove()d widget
        if self.master is not None and hasattr(self.master, "_grid_children") and self not in self.master._grid_children:
            self.master._grid_children.append(self)

    def grid(self, **kw):
        self._record_grid(kw)

    grid_configure = grid

    def grid_forget(self):
        self._grid = None
        if self.master is not None and self in getattr(self.master, "_grid_children", []):
            self.master._grid_children.remove(self)

    def grid_remove(self):
        if self._grid is not None:
            self._grid = {**self._grid, "_removed": True}

    def grid_slaves(self, row=None, column=None):
        out = []
        for c in self._grid_children:
            g = c._grid or {}
            if (row is None or g.get("row") == row) and (column is None or g.get("column", 0) == column):
                out.append(c)
        return out

    def columnconfigure(self, i, **kw):
        self._cfg.setdefault("_cols", {})[i] = kw

    def rowconfigure(self, i, **kw):
        self._cfg.setdefault("_rows", {})[i] = kw

    def pack(self, **kw):
        self._record_grid({"pack": True, **kw})

    def place(self, **kw):
        self._record_grid({"place": True, **kw})

    # ---- misc
    def winfo_children(self):
        return list(self._children)

    def winfo_width(self):
        return int(self._cfg.get("_width", self._cfg.get("width", 100)) or 100)

    def winfo_height(self):
        return int(self._cfg.get("_height", self._cfg.get("height", 30)) or 30)

    def winfo_reqwidth(self):
        return 100

    def winfo_reqheight(self):
        return 40

    def winfo_toplevel(self):
        w = self
        while w.master is not None:
            w = w.master
        return w

    def winfo_id(self):
        return 1

    def winfo_ismapped(self):
        return True

    def winfo_rootx(self):
        return (hash(self._w) % 900)

    def winfo_rooty(self):
        return (hash(self._w) % 500)

    def winfo_x(self):
        return 100

    def winfo_y(self):
        return 60

    def register(self, fn):
        return f"cmd{id(fn)}"

    def winfo_screenwidth(self):
        return 1920

    def winfo_screenheight(self):
        return 1080

    def bind(self, seq, cb=None, add=None):
        self._bindings[seq] = cb

    def state(self, spec=None):
        if spec:
            for s in spec:
                if s.startswith("!"):
                    self._state.discard(s[1:])
                else:
                    self._state.add(s)
        return tuple(self._state)

    def focus_set(self):
        pass

    def destroy(self):
        pass

    def after(self, ms, fn=None, *args):
        return "after#1"

    def after_cancel(self, _id):
        pass

    def __getattr__(self, name):          # any other Tk method is a harmless no-op
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


class Treeview(Widget):
    def __init__(self, master=None, **kw):
        super().__init__(master, **kw)
        self.rows = {}
        self._sel = ()

    def insert(self, parent, index, iid=None, values=(), **kw):
        self.rows[iid] = tuple(values)
        return iid

    def get_children(self, item=None):
        return tuple(self.rows)

    def delete(self, *items):
        for i in (items or ()):
            self.rows.pop(i, None)

    def selection(self):
        return self._sel

    def selection_set(self, iid):
        self._sel = (iid,)


class Canvas(Widget):
    def __init__(self, master=None, **kw):
        super().__init__(master, **kw)
        self.items = []

    def create_window(self, *a, **k):
        self.items.append(("window", a, k))
        return len(self.items)

    def create_polygon(self, *a, **k):
        self.items.append(("polygon", a, k))
        return len(self.items)

    def create_text(self, *a, **k):
        self.items.append(("text", a, k))
        return len(self.items)

    def delete(self, *a):
        if a and a[0] == "all":
            self.items = []


class Tk(Widget):
    def __init__(self):
        super().__init__(None)
        self._cfg.update({"_width": 1240, "_height": 800})
        self._title = ""
        self.clipboard = ""
        self.after_calls = []
        self.after_map = {}
        self.geoms = []
        self._destroyed = False

    def createcommand(self, name, fn):
        self._cfg.setdefault("commands", {})[name] = fn

    def attributes(self, name, value=None):
        if value is not None:
            self._cfg["alpha_" + name.lstrip("-")] = value
        return self._cfg.get("alpha_" + name.lstrip("-"), 1.0)

    def minsize(self, w=None, h=None):
        if w is not None:
            self._cfg["minsize"] = (w, h)

    def title(self, t=None):
        if t is not None:
            self._title = t
        return self._title

    def after(self, ms, fn=None, *args):
        self.after_calls.append((ms, fn))
        ident = f"after#{len(self.after_calls)}"
        self.after_map[ident] = (fn, args)
        return ident

    def geometry(self, spec=None):
        if spec is not None:
            self.geoms.append(spec)
        return None

    def clipboard_clear(self):
        self.clipboard = ""

    def clipboard_append(self, s):
        self.clipboard += s

    def set_size(self, w, h):
        self._cfg["_width"], self._cfg["_height"] = w, h

    def destroy(self):
        self._destroyed = True


class Style:
    store: dict = {}
    maps: dict = {}

    def __init__(self, master=None):
        pass

    def theme_use(self, name=None):
        if name is not None:
            Style.current = name
        return Style.current

    def configure(self, name, **kw):
        Style.store.setdefault(name, {}).update(kw)

    def map(self, name, **kw):
        Style.maps.setdefault(name, {}).update(kw)

    # ---- theme engine (records what the bubbly theme registers)
    themes: list = ["clam"]
    elements: dict = {}
    layouts: dict = {}
    current = "clam"

    def theme_names(self):
        return tuple(Style.themes)

    def theme_create(self, name, parent=None, settings=None):
        Style.themes.append(name)

    def element_create(self, name, etype, *args, **kw):
        if name in Style.elements:
            raise TclError(f"Duplicate element {name}")
        Style.elements[name] = (etype, args, kw)

    def layout(self, name, spec=None):
        if spec is not None:
            Style.layouts[name] = spec
        return Style.layouts.get(name, [])


class Font:
    def __init__(self, **kw):
        pass

    def measure(self, text):
        return 7 * len(text)

    def metrics(self, what=None):
        return 18


PURGE = ("blumotel.app", "blumotel.widgets", "blumotel.palette_editor", "blumotel.color_picker")


def snapshot():
    return {k: v for k, v in sys.modules.items() if k == "tkinter" or k.startswith("tkinter.") or k in PURGE}


def restore(saved):
    import blumotel
    for k in [k for k in sys.modules if k == "tkinter" or k.startswith("tkinter.") or k in PURGE]:
        del sys.modules[k]
    for attr in ("app", "widgets", "palette_editor", "color_picker"):
        if hasattr(blumotel, attr):
            delattr(blumotel, attr)
    sys.modules.update(saved)


def install():
    """Replace tkinter (and submodules) in sys.modules with this stub."""
    for name in [m for m in sys.modules if m == "tkinter" or m.startswith("tkinter.") or m in PURGE]:
        del sys.modules[name]
    import blumotel
    for attr in ("app", "widgets", "palette_editor", "color_picker"):          # the package keeps a stale attribute after sys.modules removal
        if hasattr(blumotel, attr):
            delattr(blumotel, attr)
    tk = types.ModuleType("tkinter")
    tk.TclError = TclError
    for n, c in dict(Tk=Tk, Canvas=Canvas, Frame=type("Frame", (Widget,), {}), Label=type("Label", (Widget,), {}),
                     Toplevel=type("Toplevel", (Widget,), {}), StringVar=StringVar, DoubleVar=DoubleVar, BooleanVar=BooleanVar,
                     Widget=Widget).items():
        setattr(tk, n, c)
    ttk = types.ModuleType("tkinter.ttk")
    for n in ("Frame", "Label", "Entry", "Combobox", "Scrollbar", "Scale", "Progressbar"):
        setattr(ttk, n, type(n, (Widget,), {}))
    ttk.Treeview = Treeview
    ttk.Style = Style
    font = types.ModuleType("tkinter.font")
    font.Font = Font
    font.families = lambda root=None: ("Segoe UI", "Exo Black", "Noto Sans Wancho")
    mb = types.ModuleType("tkinter.messagebox")
    mb.calls = []
    mb.answer = True

    def _rec(kind):
        def f(title=None, message=None, **k):
            mb.calls.append((kind, title, message))
            return mb.answer if kind.startswith("ask") else None
        return f
    for kind in ("showinfo", "showwarning", "showerror", "askyesno"):
        setattr(mb, kind, _rec(kind))
    fd = types.ModuleType("tkinter.filedialog")
    fd.askopenfilename = lambda **k: ""
    fd.askdirectory = lambda **k: ""
    tk.ttk, tk.font, tk.messagebox, tk.filedialog = ttk, font, mb, fd
    sys.modules.update({"tkinter": tk, "tkinter.ttk": ttk, "tkinter.font": font,
                        "tkinter.messagebox": mb, "tkinter.filedialog": fd})
    Style.store, Style.maps = {}, {}
    Style.themes, Style.elements, Style.layouts, Style.current = ["clam"], {}, {}, "clam"
    del _ALL_WIDGETS[:]
    return tk
