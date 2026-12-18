import unittest
import numpy as np
from strata.parse import source_box
from strata.parse.ocr import number, consistent, header, stacked_header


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

    def test_stacked_header_uses_rules_instead_of_glyph_strokes(self):
        image = np.full((1100,900),255,np.uint8)
        image[60:1000,[270,420,520]] = 0
        image[240,270:521] = 0
        image[100:125,[360,455]] = 0
        image[180:205,[360,455]] = 0

        def ocr(piece, use_cls):
            return [
                ([[330,100],[556,100],[556,125],[330,125]], '深厚', .99),
                ([[330,180],[480,180],[480,205],[330,205]], '度度', .99),
            ], None

        rules,start,_ = stacked_header(image,ocr)
        self.assertEqual(rules,(270,420,520))
        self.assertEqual(start,243)

    def test_turned_evidence_maps_back_to_the_source(self):
        metadata = dict(rotation=180,image_size=[900,1100])
        box = [270,240,520,300]
        self.assertEqual(source_box(box,metadata),[380,800,630,860])
        self.assertEqual(source_box(source_box(box,metadata),metadata),box)

    def test_tiled_header_keeps_original_pixel_offsets(self):
        image = np.full((1300,900),255,np.uint8)
        image[320:1000,[300,410,490]] = 0
        image[450,300:491] = 0
        boxes = iter(([],[],[
            ([[305,45],[590,45],[590,75],[305,75]],'累深层厚采长',.9),
        ],[]))

        def ocr(piece):
            return next(boxes),None

        rules,start,label = header(image,ocr,tiled=True)
        self.assertEqual(rules,(300,410,490))
        self.assertEqual(start,453)
        self.assertIn('累深层厚',label)


if __name__ == "__main__":
    unittest.main()
