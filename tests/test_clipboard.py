import unittest
from unittest import mock

from snip import clipboard


class ClipboardTest(unittest.TestCase):
    def test_empty_text_is_not_sent(self):
        with mock.patch("snip.clipboard.shutil.which") as which:
            self.assertFalse(clipboard.copy(""))
        which.assert_not_called()

    def test_uses_wl_copy_when_available(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return mock.Mock(returncode=0)

        with mock.patch("snip.clipboard.shutil.which", side_effect=lambda n: "/usr/bin/" + n), \
             mock.patch("snip.clipboard.subprocess.run", side_effect=fake_run):
            self.assertTrue(clipboard.copy("你好"))

        self.assertEqual(calls[0][0][0], "/usr/bin/wl-copy")
        self.assertEqual(calls[0][1]["input"], "你好".encode())

    def test_falls_back_to_next_backend(self):
        ran = []

        def fake_run(cmd, **kwargs):
            ran.append(cmd[0])
            if cmd[0].endswith("wl-copy"):
                raise OSError("boom")
            return mock.Mock(returncode=0)

        with mock.patch("snip.clipboard.shutil.which", side_effect=lambda n: "/usr/bin/" + n), \
             mock.patch("snip.clipboard.subprocess.run", side_effect=fake_run):
            self.assertTrue(clipboard.copy("x"))

        self.assertEqual([p.rsplit("/", 1)[-1] for p in ran], ["wl-copy", "xclip"])

    def test_no_backend_returns_false(self):
        with mock.patch("snip.clipboard.shutil.which", return_value=None):
            self.assertFalse(clipboard.copy("x"))
