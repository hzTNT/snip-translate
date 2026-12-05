import unittest

import main


class RectParseTest(unittest.TestCase):
    def test_parses_four_integers(self):
        self.assertEqual(main._rect("10,20,300,120"), (10, 20, 300, 120))

    def test_tolerates_spaces(self):
        self.assertEqual(main._rect(" 1, 2 ,3,4 "), (1, 2, 3, 4))

    def test_rejects_wrong_count(self):
        parser = main.build_parser()
        with self.assertRaises(SystemExit):
            parser.parse_args(["--rect", "1,2,3"])

    def test_defaults(self):
        args = main.build_parser().parse_args([])
        self.assertEqual(args.direction, "auto")
        self.assertFalse(args.json)
        self.assertIsNone(args.file)


if __name__ == "__main__":
    unittest.main()
