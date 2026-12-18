import unittest
from strata.parse.ocr import number, consistent


class OCRTests(unittest.TestCase):
    def test_decimal_point_is_preserved(self):
        self.assertEqual(number("139.1"), 139.1)
        self.assertEqual(number("14.1"), 14.1)
        self.assertEqual(number("6.80"), 6.8)
        self.assertEqual(number("609"), 6.09)
        self.assertIsNone(number("258."))

    def test_continuity(self):
        self.assertTrue(consistent([13.0, 6.2], 6.8))
        self.assertFalse(consistent([13.0, 6.0], 6.8))
        self.assertFalse(consistent([13.0, None], 6.8))


if __name__ == "__main__":
    unittest.main()
