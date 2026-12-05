import os
import tempfile
import unittest
from unittest import mock

from snip import pipeline


def _line(text, conf=90, x0=0, y0=0, x1=120, y1=20):
    return {"text": text, "conf": conf, "x0": x0, "y0": y0, "x1": x1, "y1": y1}


class ResolveTest(unittest.TestCase):
    def test_explicit_direction(self):
        self.assertEqual(pipeline.resolve("zh2en", "任意"), ("zh2en", "en", "zh-CN"))

    def test_auto_chinese(self):
        self.assertEqual(pipeline.resolve("auto", "这是中文"), ("zh2en", "en", "auto"))

    def test_auto_english(self):
        self.assertEqual(pipeline.resolve("auto", "plain english"), ("en2zh", "zh-CN", "auto"))


class TranslateImageTest(unittest.TestCase):
    def setUp(self):
        # pipeline 会检查路径是否存在，所以给一个真实的空文件
        handle, self.path = tempfile.mkstemp(suffix=".png")
        os.close(handle)

    def tearDown(self):
        os.unlink(self.path)

    def _run(self, raw, direction="en2zh", translation="你好世界", render=False):
        with mock.patch("snip.ocr.run", return_value=raw), \
             mock.patch("snip.textproc.translate", return_value=translation):
            return pipeline.translate_image(
                path=self.path, direction=direction, do_render=render
            )

    def test_json_shape(self):
        raw = {"text": "Hello world", "lines": [_line("Hello world")]}
        result = self._run(raw)
        for key in ("src", "trans", "lang", "direction", "lines"):
            self.assertIn(key, result)
        self.assertEqual(result["direction"], "en2zh")
        self.assertEqual(result["lang"], "zh-CN")
        self.assertEqual(result["lines"][0]["trans"], "你好世界")

    def test_empty_when_no_lines(self):
        result = self._run({"text": "", "lines": []})
        self.assertTrue(result["empty"])
        self.assertEqual(result["message"], pipeline.EMPTY_MESSAGE)

    def test_no_image_available(self):
        with mock.patch("snip.config.latest_shot", return_value=None):
            result = pipeline.translate_image(path=None, direction="en2zh")
        self.assertIn("error", result)

    def test_missing_image_is_reported(self):
        result = pipeline.translate_image(path="/nonexistent/x.png", direction="en2zh")
        self.assertIn("图片不存在", result["error"])

    def test_relative_path_is_made_absolute(self):
        # OCR 子进程的 cwd 是安装目录，相对路径必须先落成绝对路径
        name = os.path.basename(self.path)
        cwd = os.getcwd()
        os.chdir(os.path.dirname(self.path))
        try:
            with mock.patch("snip.ocr.run", return_value={"text": "", "lines": []}) as run:
                pipeline.translate_image(path=name, direction="en2zh")
        finally:
            os.chdir(cwd)
        self.assertEqual(run.call_args.args[0], self.path)

    def test_render_adds_overlay_fields(self):
        raw = {"text": "Hello world", "lines": [_line("Hello world")]}
        with mock.patch("snip.render.render_overlay", return_value=("/tmp/x.png", (10, 20))):
            result = self._run(raw, render=True)
        self.assertEqual(result["overlay"], "/tmp/x.png")
        self.assertEqual(result["overlay_size"], [10, 20])
