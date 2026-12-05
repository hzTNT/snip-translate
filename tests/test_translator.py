import unittest
from unittest import mock

from snip import translator


class SplitTest(unittest.TestCase):
    def test_short_text_is_single_chunk(self):
        self.assertEqual(translator._split("hello", 100), ["hello"])

    def test_splits_on_paragraph_boundary(self):
        chunks = translator._split("aa\nbb\ncc", 5)
        self.assertEqual(chunks, ["aa\nbb", "cc"])

    def test_never_drops_content(self):
        text = "x" * 4000
        self.assertEqual("".join(translator._split(text)), text)


class GuessLangTest(unittest.TestCase):
    def test_chinese(self):
        self.assertEqual(translator.guess_lang("这是一个中文句子"), "zh")

    def test_english(self):
        self.assertEqual(translator.guess_lang("this is an english sentence"), "en")

    def test_japanese_kana_wins_over_han(self):
        self.assertEqual(translator.guess_lang("これはテストです"), "ja")

    def test_empty_defaults_to_english(self):
        self.assertEqual(translator.guess_lang(""), "en")


class TranslateTest(unittest.TestCase):
    def test_empty_input_returns_empty(self):
        self.assertEqual(translator.translate("   "), "")

    def test_long_text_is_joined_back_in_order(self):
        text = "a" * 2000 + "\n" + "b" * 2000
        with mock.patch.object(
            translator, "_translate_chunk", side_effect=lambda c, t, s: c
        ):
            self.assertEqual(translator.translate(text), text)

    def test_backend_failure_returns_original(self):
        with mock.patch.object(translator, "_google", side_effect=OSError("down")), \
             mock.patch.object(translator, "_mymemory", side_effect=OSError("down")):
            self.assertEqual(translator._translate_chunk("hello", "zh-CN", "en"), "hello")

    def test_mymemory_used_when_google_fails(self):
        with mock.patch.object(translator, "_google", side_effect=OSError("down")), \
             mock.patch.object(translator, "_mymemory", return_value=" 你好 "):
            self.assertEqual(translator._translate_chunk("hello", "zh-CN", "en"), "你好")
