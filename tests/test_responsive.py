"""Responsive card grid: rows wrap instead of clipping, labels wrap to the space they get, and the window layout
never gives a card less width than its content needs (the 'Clip & Export cut off' bug)."""
import unittest

from tests import fake_tk
from blumotel import layout


class ReflowRowTests(unittest.TestCase):
    def setUp(self):
        self._saved = fake_tk.snapshot()
        self.tk = fake_tk.install()
        from blumotel import widgets
        self.w = widgets
        self.root = self.tk.Tk()

    def tearDown(self):
        fake_tk.restore(self._saved)

    def item(self, row, w, h=30):
        lab = self.tk.ttk.Label(row)
        lab.winfo_reqwidth = lambda: w
        lab.winfo_reqheight = lambda: h
        return lab

    def test_controls_wrap_onto_new_lines_when_narrow(self):
        row = self.w.ReflowRow(self.root, gap=8, vgap=6)
        entry, browse, open_ = self.item(row, 140), self.item(row, 90), self.item(row, 110)
        row.add(entry, stretch=True, min_width=140); row.add(browse); row.add(open_)
        names = lambda lines: [[{entry: "E", browse: "B", open_: "O"}[i[0]] for i in ln] for ln in lines]
        self.assertEqual(names(row.plan(500)), [["E", "B", "O"]])            # wide card: one line
        self.assertEqual(names(row.plan(300)), [["E", "B"], ["O"]])          # narrower: last button moves down
        self.assertEqual(names(row.plan(150)), [["E"], ["B"], ["O"]])        # very narrow: one per line

    def test_layout_stretches_and_reports_small_width_and_correct_height(self):
        row = self.w.ReflowRow(self.root, gap=8, vgap=6)
        a, b = self.item(row, 140, 34), self.item(row, 90, 30)
        row.add(a, stretch=True); row.add(b)
        row._cfg["_width"] = 400; row.layout()
        self.assertEqual(a._grid["width"], 400 - 90 - 8)                      # text box takes the spare width
        self.assertEqual(row._cfg["height"], 34)
        self.assertEqual(row._cfg["width"], 140)                              # asks only for its widest control
        row._cfg["_width"] = 200; row.layout()
        self.assertEqual(row.lines, [[a], [b]])
        self.assertEqual(row._cfg["height"], 34 + 6 + 30)
        self.assertEqual(a._grid["width"], 200)                               # alone on its line: full width
        self.assertEqual(b._grid["y"], 40)

    def test_forced_newline(self):
        row = self.w.ReflowRow(self.root)
        a, b, hint = self.item(row, 60), self.item(row, 60), self.item(row, 100)
        row.add(a); row.add(b); row.add(hint, stretch=True, newline=True)
        self.assertEqual([[i[0] for i in ln] for ln in row.plan(1000)], [[a, b], [hint]])

    def test_wrap_label_follows_its_width(self):
        lab = self.w.WrapLabel(self.root, text="x " * 80)
        self.assertEqual(lab._cfg["width"], 16)                               # small request: never widens a card
        lab._on_size(type("E", (), {"width": 330})())
        self.assertEqual(lab._cfg["wraplength"], 326)
        lab._on_size(type("E", (), {"width": 331})())                         # tiny changes ignored (no feedback loops)
        self.assertEqual(lab._cfg["wraplength"], 326)


class LayoutMathTests(unittest.TestCase):
    def test_every_card_gets_at_least_its_content_width(self):
        """Simulate Tk's proportional ('uniform') split at the computed minimum width: nothing may be cut off."""
        cards = [((700, 500), (420, 520), (300, 480)), ((380, 500), (470, 520), (260, 480)),
                 ((300, 400), (300, 400), (400, 400)), ((520, 600), (300, 300), (300, 300))]
        for yt, clip, cap in cards:
            for name in ("wide", "medium", "compact"):
                spec = layout.spec_for_name(name, 900)
                need_w, _ = layout.required_size(spec, yt, clip, cap, 600, 250, 40)
                inner = need_w - 2 * spec.outer_pad
                g = spec.gap
                if name in ("wide", "medium"):
                    w = layout.WEIGHTS[name]
                    cols = [inner * x / sum(w) for x in w]
                    if name == "wide":
                        got = [(cols[0], yt[0] + g), (cols[1], clip[0] + g), (cols[2], cap[0])]
                    else:
                        got = [(cols[0], yt[0] + g), (cols[1], clip[0]), (cols[1], cap[0])]
                else:
                    got = [(inner, yt[0]), (inner / 2, cap[0] + g), (inner / 2, clip[0])]
                for have, want in got:
                    self.assertGreaterEqual(have + 0.5, want, (name, yt, clip, cap))

    def test_old_maths_would_have_clipped_the_clip_card(self):
        """The screenshot case: sum of widths fits, but the 4/12 share of the row is narrower than the card."""
        spec = layout.spec_for_name("wide", 900)
        yt, clip, cap = (420, 500), (480, 520), (300, 480)
        old_inner = yt[0] + clip[0] + cap[0] + 2 * spec.gap                    # what the previous version required
        self.assertLess(old_inner * 4 / 12, clip[0])                          # -> card 3 got cut off
        need_w, _ = layout.required_size(spec, yt, clip, cap, 600, 250, 40)
        self.assertGreaterEqual((need_w - 2 * spec.outer_pad) * 4 / 12, clip[0] + spec.gap - 0.5)


if __name__ == "__main__":
    unittest.main()


class ScrollAreaTests(unittest.TestCase):
    """When the screen is too short (the Preview/Export buttons fell below the window), the cards scroll."""

    def setUp(self):
        self._saved = fake_tk.snapshot()
        self.tk = fake_tk.install()
        from blumotel import widgets
        from blumotel.themes import build_theme
        self.root = self.tk.Tk()
        self.area = widgets.ScrollArea(self.root, build_theme("Lavender Mist", False))
        self.scrolled = []
        self.area.canvas.yview_scroll = lambda n, what: self.scrolled.append(n)

    def tearDown(self):
        fake_tk.restore(self._saved)

    def size(self, body_h, view_h, width=900):
        a = self.area
        a.body.winfo_reqheight = lambda: body_h
        a.body.winfo_reqwidth = lambda: width
        a.canvas.winfo_height = lambda: view_h
        a.canvas.winfo_width = lambda: width
        a._update()

    def test_scrollbar_only_when_cards_do_not_fit(self):
        a = self.area
        self.size(900, 1000)
        self.assertFalse(a.scrollable); self.assertTrue(a.sbar._grid.get("_removed"))
        self.assertEqual(a.canvas._cfg["height"], 900)                        # asks for its natural height
        self.size(1300, 1000)                                                 # short screen: content taller than view
        self.assertTrue(a.scrollable); self.assertFalse(a.sbar._grid.get("_removed"))
        self.assertEqual(a.canvas._cfg["scrollregion"], (0, 0, 900, 1300))   # everything reachable
        self.size(900, 1000)
        self.assertFalse(a.scrollable)

    def test_mouse_wheel_scrolls_cards_but_not_over_lists(self):
        a = self.area
        self.size(1300, 1000)
        child = self.tk.ttk.Frame(a.body)
        ev = type("E", (), {"widget": child, "delta": -120})()
        self.assertEqual(a._on_wheel(ev), "break"); self.assertEqual(self.scrolled, [1])
        tree = self.tk.ttk.Treeview(a.body)
        tree.winfo_class = lambda: "Treeview"
        self.assertIsNone(a._on_wheel(type("E", (), {"widget": tree, "delta": -120})()))
        self.assertEqual(self.scrolled, [1])                                  # the list scrolls itself
        outside = self.tk.ttk.Frame(self.root)
        self.assertIsNone(a._on_wheel(type("E", (), {"widget": outside, "delta": -120})()))
        self.size(900, 1000)
        self.assertIsNone(a._on_wheel(ev))                                    # nothing to scroll when it all fits
