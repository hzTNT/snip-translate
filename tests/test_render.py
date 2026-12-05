import os
import tempfile
import unittest

from PIL import Image

from snip import render


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="snip-test-")
        self.src = os.path.join(self.tmp, "src.png")
        Image.new("RGB", (400, 200), (255, 255, 255)).save(self.src)

    def test_draws_overlay_and_keeps_size(self):
        lines = [
            {"trans": "你好世界", "x0": 10, "y0": 10, "x1": 200, "y1": 30},
            {"trans": "second block", "x0": 10, "y0": 50, "x1": 220, "y1": 70},
        ]
        out = os.path.join(self.tmp, "out.png")
        path, size = render.render_overlay(lines, self.src, out)
        self.assertEqual(path, out)
        self.assertEqual(size, (400, 200))
        with Image.open(out) as img:
            self.assertEqual(img.size, (400, 200))
            self.assertNotEqual(img.getpixel((15, 15)), (255, 255, 255))

    def test_returns_none_without_drawable_lines(self):
        path, size = render.render_overlay([], self.src, os.path.join(self.tmp, "x.png"))
        self.assertIsNone(path)
        self.assertEqual(size, (400, 200))

    def test_zero_width_boxes_are_skipped(self):
        lines = [{"trans": "x", "x0": 10, "y0": 10, "x1": 10, "y1": 10}]
        path, _ = render.render_overlay(lines, self.src, os.path.join(self.tmp, "y.png"))
        self.assertIsNone(path)


class FontConfigTest(unittest.TestCase):
    def tearDown(self):
        render.configure(None)

    def test_unknown_font_falls_back_instead_of_crashing(self):
        tmp = tempfile.mkdtemp(prefix="snip-test-")
        src = os.path.join(tmp, "src.png")
        Image.new("RGB", (200, 100), (255, 255, 255)).save(src)
        render.configure("/nonexistent/font.ttf")
        path, _ = render.render_overlay(
            [{"trans": "hello", "x0": 5, "y0": 5, "x1": 120, "y1": 25}],
            src,
            os.path.join(tmp, "out.png"),
        )
        self.assertIsNotNone(path)


class WrapTest(unittest.TestCase):
    def test_wraps_long_latin_text(self):
        font = render._font(16)
        rows = render._wrap("word " * 30, font, 120)
        self.assertGreater(len(rows), 1)
        for row in rows:
            self.assertLessEqual(font.getlength(row), 120)

    def test_keeps_short_text_single_line(self):
        font = render._font(16)
        self.assertEqual(render._wrap("hi", font, 400), ["hi"])
