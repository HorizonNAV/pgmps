import unittest
import zlib
from array import array

from pgm_editor.pgm import PGMImage
from pgm_editor.png import encode_png, png_info


def image(values, width, height, maxval=255):
    return PGMImage(width, height, maxval, array("H", values))


class PNGTest(unittest.TestCase):
    def test_signature_and_size_8bit(self):
        img = image([0, 64, 128, 255], 2, 2)
        data = encode_png(img)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height, bit_depth, color_type, idat = png_info(data)
        self.assertEqual((width, height), (2, 2))
        self.assertEqual(bit_depth, 8)
        self.assertEqual(color_type, 0)  # 灰度
        raw = zlib.decompress(idat)
        self.assertEqual(raw, b"\x00\x00\x40\x00\x80\xff")

    def test_16bit(self):
        img = image([0, 65535, 1, 256], 2, 2, maxval=65535)
        width, height, bit_depth, color_type, idat = png_info(encode_png(img))
        self.assertEqual(bit_depth, 16)
        raw = zlib.decompress(idat)
        self.assertEqual(raw[0], 0)
        self.assertEqual(raw[1:5], b"\x00\x00\xff\xff")
        self.assertEqual(raw[5], 0)
        self.assertEqual(raw[6:10], b"\x00\x01\x01\x00")

    def test_8bit_maxval_scaling(self):
        img = image([0, 50, 100], 3, 1, maxval=200)
        _, _, bit_depth, _, idat = png_info(encode_png(img))
        self.assertEqual(bit_depth, 8)
        self.assertEqual(zlib.decompress(idat), b"\x00\x00\x40\x80")


if __name__ == "__main__":
    unittest.main()
