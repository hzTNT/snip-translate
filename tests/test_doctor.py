"""环境自检的检查项与报告排版。"""

import os
import subprocess
import tempfile
import unittest
from unittest import mock

from snip import doctor


def _cp(stdout, returncode=0):
    return subprocess.CompletedProcess(args=["node"], returncode=returncode, stdout=stdout, stderr="")


class PythonCheckTest(unittest.TestCase):
    def test_current_interpreter_passes(self):
        row = doctor.check_python()
        self.assertTrue(row.ok)
        self.assertIn(".", row.detail)


class NodeCheckTest(unittest.TestCase):
    def test_new_enough_node_passes(self):
        with mock.patch.object(doctor.shutil, "which", return_value="/usr/bin/node"), mock.patch.object(
            doctor.subprocess, "run", return_value=_cp("v20.11.0\n")
        ):
            row = doctor.check_node()
        self.assertTrue(row.ok, row)
        self.assertIn("v20.11.0", row.detail)

    def test_old_node_is_reported(self):
        with mock.patch.object(doctor.shutil, "which", return_value="/usr/bin/node"), mock.patch.object(
            doctor.subprocess, "run", return_value=_cp("v16.20.2\n")
        ):
            row = doctor.check_node()
        self.assertFalse(row.ok)
        self.assertIn("16.20.2", row.detail)

    def test_unparsable_version_is_not_ok(self):
        with mock.patch.object(doctor.shutil, "which", return_value="/usr/bin/node"), mock.patch.object(
            doctor.subprocess, "run", return_value=_cp("nonsense\n")
        ):
            self.assertFalse(doctor.check_node().ok)

    def test_missing_binary_is_not_ok(self):
        with mock.patch.object(doctor.config, "NODE", "/nonexistent/node"), mock.patch.object(
            doctor.shutil, "which", return_value=None
        ):
            row = doctor.check_node()
        self.assertFalse(row.ok)
        self.assertIn("SNIP_NODE", row.detail)


class ModelsCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        os.makedirs(os.path.join(self.base, "tessdata"))
        self.patcher = mock.patch.object(doctor.config, "BASE", self.base)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def _put(self, lang):
        with open(os.path.join(self.base, "tessdata", f"{lang}.traineddata.gz"), "wb") as fh:
            fh.write(b"fake")

    def test_missing_models_name_the_language(self):
        with mock.patch.object(doctor.config, "OCR_LANGS", "chi_sim+eng"):
            self._put("chi_sim")
            row = doctor.check_models()
        self.assertFalse(row.ok)
        self.assertIn("eng", row.detail)
        self.assertNotIn("chi_sim,", row.detail)

    def test_both_models_present(self):
        with mock.patch.object(doctor.config, "OCR_LANGS", "chi_sim+eng"):
            self._put("chi_sim")
            self._put("eng")
            row = doctor.check_models()
        self.assertTrue(row.ok, row)
        self.assertIn("chi_sim, eng", row.detail)


class ReportTest(unittest.TestCase):
    def test_all_ready(self):
        report = doctor.format_report([doctor.Row("Python", True, "3.12.0")])
        self.assertIn("✓ Python", report)
        self.assertTrue(report.endswith("全部就绪。"))

    def test_lists_unfinished_items(self):
        report = doctor.format_report(
            [doctor.Row("Python", True, "3.12.0"), doctor.Row("OCR 模型", False, "缺 eng")]
        )
        self.assertIn("✗ OCR 模型", report)
        self.assertIn("1 项待处理：OCR 模型", report)

    def test_cjk_columns_align(self):
        self.assertEqual(doctor._width("OCR 模型"), 8)  # 3 + 空格 + 两个汉字各两格
        self.assertEqual(doctor._pad("配置", 10), "配置" + " " * 6)

    def test_run_returns_failure_when_a_check_fails(self):
        with mock.patch.object(doctor, "collect", return_value=[doctor.Row("X", False, "y")]), mock.patch(
            "builtins.print"
        ):
            self.assertEqual(doctor.run(), 1)
        with mock.patch.object(doctor, "collect", return_value=[doctor.Row("X", True)]), mock.patch(
            "builtins.print"
        ):
            self.assertEqual(doctor.run(), 0)


class CollectTest(unittest.TestCase):
    def test_covers_the_runtime_surface(self):
        names = [row.name for row in doctor.collect()]
        for expected in ("Python", "GTK4 / libadwaita", "Pillow", "Node.js", "OCR 模型", "配置"):
            self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()
