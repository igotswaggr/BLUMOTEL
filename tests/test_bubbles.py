"""Bubbly rounded look: pure Pillow rendering + installing the ttk image elements (against the recording fake Tk)."""
import types
import unittest

from PIL import Image

from blumotel import bubbles
from blumotel.themes import ALL_PALETTE_NAMES, build_theme, contrast_ratio, hex_to_rgb


class RenderTests(unittest.TestCase):
    def test_field_has_transparent_round_corners_and_solid_middle(self):
        im = bubbles.render_field(15, "#AABBCC")
        self.assertEqual(im.size, (34, 34))
        self.assertEqual(im.getpixel((0, 0))[3], 0)                        # rounded: corner is see-through
        self.assertEqual(im.getpixel((17, 17)), (*hex_to_rgb("#AABBCC"), 255))
        self.assertEqual(im.getpixel((17, 0))[3], 255)                     # straight edge is solid (9-slice safe)

    def test_focus_ring_colours_the_edge_only(self):
        im = bubbles.render_field(15, "#FFFFFF", ring="#000000", ring_w=2)
        self.assertEqual(im.getpixel((17, 17))[:3], (255, 255, 255))
        self.assertLess(sum(im.getpixel((17, 0))[:3]), 60)

    def test_knob_chevron_and_pills_have_transparent_backgrounds(self):
        knob = bubbles.render_knob(22, 3, "#8866CC", "#FFFFFF", "#000000", 3)
        self.assertEqual(knob.size, (28, 28))
        self.assertEqual(knob.getpixel((0, 0))[3], 0)
        self.assertEqual(knob.getpixel((14, 14))[:3], hex_to_rgb("#8866CC"))    # coloured centre
        self.assertEqual(knob.getpixel((14, 5))[:3], (255, 255, 255))             # light ring
        chev = bubbles.render_chevron(22, 16, "#111111", 2)
        self.assertEqual(chev.getpixel((0, 0))[3], 0)
        self.assertGreater(chev.getchannel("A").getextrema()[1], 200)
        pill = bubbles.render_hpill(20, 8, "#123456")
        self.assertEqual(pill.getpixel((0, 0))[3], 0); self.assertEqual(pill.getpixel((10, 4))[3], 255)
        vp = bubbles.render_vpill(12, 28, 2, "#123456")
        self.assertEqual(vp.getpixel((0, 14))[3], 0); self.assertEqual(vp.getpixel((6, 14))[3], 255)

    def test_round_corners_on_artwork(self):
        im = Image.new("RGB", (120, 90), "#FF0000")
        out = bubbles.round_corners(im, 14)
        self.assertEqual(out.size, (120, 90))
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertEqual(out.getpixel((60, 45)), (255, 0, 0, 255))
        self.assertEqual(bubbles.round_corners(im, 14, bg="#00FF00").getpixel((0, 0))[:3], (0, 255, 0))

    def test_colours_readable_in_every_palette_and_mode(self):
        for p in ALL_PALETTE_NAMES:
            for dark in (False, True):
                t = build_theme(p, dark)
                c = bubbles.colours(t)
                for fill in ("field", "field_focus", "field_hover", "hdr", "hdr_focus", "hdr_hover"):
                    self.assertGreaterEqual(contrast_ratio(t.text, c[fill]), 4.5, f"{p}/{dark}/{fill}")
                    self.assertGreaterEqual(contrast_ratio(c["arrow"], c[fill]), 4.5)
                for part in ("knob", "thumb", "prog_bar"):                         # moving parts: WCAG non-text 3:1
                    self.assertGreaterEqual(contrast_ratio(c[part], t.surface), 3.0, f"{p}/{dark}/{part}")
                    self.assertGreaterEqual(contrast_ratio(c[part], t.bg), 3.0, f"{p}/{dark}/{part}")
                    self.assertGreaterEqual(contrast_ratio(c[part], c["track"]), 2.0, f"{p}/{dark}/{part}/track")


def tiles_needed(img_size, border, widget_size):
    """How many times Tk draws an image element's middle to cover a widget (it tiles, it does not stretch)."""
    import math
    l, t, r, b = border
    mw, mh = img_size[0] - l - r, img_size[1] - t - b
    need_w, need_h = max(0, widget_size[0] - l - r), max(0, widget_size[1] - t - b)
    return max(1, math.ceil(need_w / max(1, mw))) * max(1, math.ceil(need_h / max(1, mh)))


class PerformanceTests(unittest.TestCase):
    def test_each_control_is_drawn_from_only_a_few_tiles(self):
        """Regression: 4 px image middles meant hundreds of alpha-blended draws per text box -> very laggy app."""
        for k in (1.0, 1.5, 2.0):
            bt = bubbles.BubbleTheme(None, None, scale=k)
            imgs = bt.render_all(build_theme("Lavender Mist", False))
            fb = bt.px(bubbles.FIELD_R) + 1
            sw, th, ph = bt.px(bubbles.SCROLL_W), bt.px(bubbles.SCALE_TRACK_H), bt.px(bubbles.PROG_H)
            cases = [("entry", (fb,) * 4, (int(600 * k), int(40 * k))),            # a wide text box
                     ("hdr", (fb,) * 4, (int(220 * k), int(38 * k))),
                     ("vthumb", (0, sw // 2 + 1, 0, sw // 2 + 1), (sw, int(300 * k))),
                     ("strough", (th // 2 + 1, 0, th // 2 + 1, 0), (int(500 * k), th)),
                     ("pbar", (ph // 2 + 1, 0, ph // 2 + 1, 0), (int(170 * k), ph))]
            for name, border, size in cases:
                self.assertLessEqual(tiles_needed(imgs[name].size, border, size), 2, (k, name))

    def test_expand_keeps_corners_and_fills_middle(self):
        small = bubbles.render_field(10, "#336699")
        big = bubbles.expand(small, (11,) * 4, (300, 60))
        self.assertEqual(big.size, (300, 60))
        self.assertEqual(big.getpixel((0, 0))[3], 0)
        self.assertEqual(big.getpixel((299, 59))[3], 0)
        self.assertEqual(big.getpixel((150, 30)), (0x33, 0x66, 0x99, 255))
        self.assertEqual(big.getpixel((150, 0))[3], 255)

    def test_every_rendered_field_is_solid_in_the_middle(self):
        """Regression: a border 1 px too wide left the expanded middle transparent (see-through text boxes)."""
        imgs = bubbles.BubbleTheme(None, None, scale=1.25).render_all(build_theme("Rosewater", True))
        for name in ("entry", "entry_focus", "hdr", "hdr_hover", "vthumb", "strough", "pbar"):
            im = imgs[name]
            self.assertEqual(im.getpixel((im.width // 2, im.height // 2))[3], 255, name)


class InstallTests(unittest.TestCase):
    def setUp(self):
        from tests import fake_tk
        self.fake = fake_tk
        self._saved = fake_tk.snapshot()
        fake_tk.install()

    def tearDown(self):
        self.fake.restore(self._saved)

    def _photo_stub(self):
        pasted = []

        class Photo:
            def __init__(self, im, master=None):
                self.size = im.size

            def paste(self, im):
                assert im.size == self.size          # in-place repaint needs identical geometry
                pasted.append(im)
        return types.SimpleNamespace(PhotoImage=Photo), pasted

    def test_install_registers_rounded_elements_and_repaints_in_place(self):
        import sys
        stub, pasted = self._photo_stub()
        saved_pil = sys.modules.get("PIL.ImageTk")
        sys.modules["PIL.ImageTk"] = stub
        import PIL
        saved_attr = getattr(PIL, "ImageTk", None)
        PIL.ImageTk = stub
        try:
            S = self.fake.Style
            bt = bubbles.BubbleTheme(None, S(), scale=1.5)
            light, dark = build_theme("Lavender Mist", False), build_theme("Lavender Mist", True)
            self.assertTrue(bt.install(light))
            self.assertEqual(S.current, bubbles.THEME_NAME)
            for el in ("Entry.field", "Combobox.field", "Header.Combobox.field", "Combobox.downarrow",
                       "Vertical.Scrollbar.thumb", "Horizontal.Scale.slider", "Horizontal.Progressbar.pbar"):
                self.assertIn(el, S.elements)
                self.assertEqual(S.elements[el][0], "image")
            for lay in ("TEntry", "TCombobox", "Header.TCombobox", "Vertical.TScrollbar",
                        "Horizontal.TScale", "Horizontal.TProgressbar"):
                self.assertIn(lay, S.layouts)
            self.assertEqual(S.elements["Entry.field"][2]["border"], bt.px(bubbles.FIELD_R) + 1)   # scaled for the screen
            # Regression: stretched elements must request a SMALL size, not their large tiled image's size
            # (otherwise text boxes became ~80 px tall and the Clip & Export buttons fell off the screen).
            for el, (etype, args, kw) in S.elements.items():
                if el in ("Combobox.downarrow", "Horizontal.Scale.slider"):
                    continue
                img = bt.photos[[k for k, v in bt.photos.items() if v is args[0]][0]]
                self.assertIn("width", kw, el); self.assertIn("height", kw, el)
                self.assertLess(kw["height"], img.size[1] if kw["height"] > 20 else 10 ** 6, el)
                self.assertLessEqual(kw["height"], bt.px(40), el)                # a text box asks for <= ~40 px
                self.assertLessEqual(kw["width"], bt.px(40), el)
            bt.update(light); self.assertEqual(pasted, [])                                      # unchanged colours: no work
            bt.update(dark); self.assertEqual(len(pasted), len(bt.photos))
        finally:
            if saved_pil is None:
                sys.modules.pop("PIL.ImageTk", None)
            else:
                sys.modules["PIL.ImageTk"] = saved_pil
            if saved_attr is None:
                if hasattr(PIL, "ImageTk"):
                    delattr(PIL, "ImageTk")
            else:
                PIL.ImageTk = saved_attr

    def test_falls_back_to_flat_clam_when_images_cannot_be_made(self):
        S = self.fake.Style
        bt = bubbles.BubbleTheme(None, S())
        bt.render_all = lambda t: (_ for _ in ()).throw(RuntimeError("no Tk images"))
        self.assertFalse(bt.install(build_theme("Rosewater", False)))
        self.assertEqual(S.current, "clam")
        bt.update(build_theme("Rosewater", True))                       # harmless no-op


if __name__ == "__main__":
    unittest.main()
