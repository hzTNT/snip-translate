import unittest

from snip import textproc


def make_line(text, y0=0, y1=20, x0=0, x1=100, conf=90):
    return {
        "text": text,
        "conf": conf,
        "x0": x0,
        "y0": y0,
        "x1": x1,
        "y1": y1,
        "span": 1,
    }


class CleanTextTest(unittest.TestCase):
    def test_joins_ocr_wrapped_chinese(self):
        self.assertEqual(textproc.clean_text("这是一个被换行\n切断的句子"), "这是一个被换行切断的句子")

    def test_does_not_join_after_full_stop(self):
        self.assertEqual(textproc.clean_text("第一句。\n第二句"), "第一句。\n第二句")

    def test_drops_separator_noise(self):
        self.assertEqual(textproc.clean_text("a\n|\n-\n__\nb"), "a\nb")

    def test_list_item_starts_new_line(self):
        self.assertEqual(textproc.clean_text("标题\n- 第一项"), "标题\n- 第一项")

    def test_despace_between_han(self):
        # tesseract 会在汉字之间插空格，残留会让后端按空格断词、译文稀碎
        self.assertEqual(textproc.clean_text("截 图 取 词"), "截图取词")


class DespaceTest(unittest.TestCase):
    def test_keeps_latin_spaces(self):
        self.assertEqual(textproc.despace_cjk("take a screenshot"), "take a screenshot")

    def test_keeps_space_between_han_and_latin(self):
        self.assertEqual(textproc.despace_cjk("用 GTK 写界面"), "用 GTK 写界面")

    def test_handles_empty(self):
        self.assertEqual(textproc.despace_cjk(""), "")
        self.assertEqual(textproc.despace_cjk(None), "")


class MergeLinesTest(unittest.TestCase):
    def test_merges_same_paragraph(self):
        rows = textproc.merge_lines(
            [make_line("前半句", y0=0, y1=20), make_line("后半句", y0=22, y1=42)]
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "前半句后半句")
        self.assertEqual(rows[0]["span"], 2)
        self.assertEqual(rows[0]["y1"], 42)

    def test_stops_at_sentence_end(self):
        rows = textproc.merge_lines(
            [make_line("结束。", y0=0, y1=20), make_line("新句子", y0=22, y1=42)]
        )
        self.assertEqual(len(rows), 2)

    def test_gap_near_line_height_is_new_block(self):
        # 行距接近一个行高就说明是两段，不是同一段被折断
        rows = textproc.merge_lines(
            [make_line("上", y0=0, y1=20), make_line("下", y0=39, y1=59)]
        )
        self.assertEqual(len(rows), 2)

    def test_big_vertical_gap_is_new_block(self):
        rows = textproc.merge_lines(
            [make_line("上", y0=0, y1=20), make_line("下", y0=60, y1=80)]
        )
        self.assertEqual(len(rows), 2)

    def test_skips_empty_text(self):
        self.assertEqual(textproc.merge_lines([make_line("  ")]), [])


class TranslateBlocksTest(unittest.TestCase):
    def setUp(self):
        self._original = textproc.translate
        textproc.translate = lambda text, target, source: "译"

    def tearDown(self):
        textproc.translate = self._original

    def test_only_han_runs_are_translated(self):
        out = textproc.translate_line("中文abc中文", "en", "zh-CN", "zh2en")
        self.assertEqual(out, "译abc译")

    def test_mostly_chinese_goes_as_whole_line(self):
        out = textproc.translate_line("这是一个完整的中文句子", "en", "zh-CN", "zh2en")
        self.assertEqual(out, "译")

    def test_line_without_source_language_is_skipped(self):
        self.assertIsNone(textproc.translate_line("plain english only", "en", "zh-CN", "zh2en"))
        self.assertIsNone(textproc.translate_line("只有中文", "zh-CN", "en", "en2zh"))

    def test_en2zh_keeps_han_text(self):
        out = textproc.translate_line("hello 世界", "zh-CN", "en", "en2zh")
        self.assertEqual(out, "译 世界")


class QualityTest(unittest.TestCase):
    def test_zh2en_rejects_leftover_han(self):
        self.assertFalse(textproc.translation_ok("还是中文", "zh2en"))

    def test_en2zh_requires_han(self):
        self.assertFalse(textproc.translation_ok("still english", "en2zh"))
        self.assertTrue(textproc.translation_ok("你好", "en2zh"))

    def test_garbage_detector(self):
        self.assertTrue(textproc._looks_like_garbage("pa FH EHO vd ao Xu"))
        self.assertFalse(textproc._looks_like_garbage("This is a real sentence here"))

    def test_clean_translation_normalizes_punct(self):
        self.assertEqual(textproc.clean_translation("你好，世界。", "zh2en"), "你好, 世界.")

    def test_clean_translation_collapses_duplicates(self):
        self.assertEqual(textproc.clean_translation("done.. ok!!", "zh2en"), "done. ok!")


class TranslateLinesTest(unittest.TestCase):
    def setUp(self):
        self._original = textproc.translate
        textproc.translate = lambda text, target, source: "译文"

    def tearDown(self):
        textproc.translate = self._original

    def test_drops_low_confidence_rows(self):
        rows = textproc.translate_lines(
            [make_line("hello", conf=10)], "en2zh", "zh-CN", "en", min_conf=55
        )
        self.assertEqual(rows, [])

    def test_despaces_source_before_translating(self):
        textproc.translate = lambda text, target, source: "translated"
        rows = textproc.translate_lines([make_line("中 文 字")], "zh2en", "en", "zh-CN")
        self.assertEqual(rows[0]["text"], "中文字")

    def test_keeps_bbox_and_translation(self):
        rows = textproc.translate_lines(
            [make_line("hello", x0=5, y0=6, x1=50, y1=26)], "en2zh", "zh-CN", "en"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["trans"], "译文")
        self.assertEqual((rows[0]["x0"], rows[0]["y1"]), (5, 26))
