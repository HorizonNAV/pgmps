import unittest
from array import array

from pgm_editor.pgm import PGMError, PGMImage, load_pgm, parse_pgm


def make_image(values, width, height, maxval=255):
    return PGMImage(width, height, maxval, array("H", values))


class PGMImageTest(unittest.TestCase):
    def test_rejects_bad_size(self):
        with self.assertRaises(ValueError):
            PGMImage(0, 1, 255, [])
        with self.assertRaises(ValueError):
            PGMImage(2, 2, 0, [0, 0, 0, 0])
        with self.assertRaises(ValueError):
            PGMImage(2, 2, 255, [0, 0, 0])

    def test_get_set(self):
        image = make_image([1, 2, 3, 4], 2, 2)
        self.assertEqual(image.get(1, 0), 2)
        image.set(1, 0, 9)
        self.assertEqual(image.pixels[1], 9)
        with self.assertRaises(ValueError):
            image.set(0, 0, 300)

    def test_8bit_conversion(self):
        image = make_image([0, 127, 1000, 2000], 2, 2, maxval=2000)
        self.assertEqual(bytes(image.to_8bit_bytes()), bytes([0, 16, 128, 255]))


class ParseTest(unittest.TestCase):
    def test_p5_roundtrip(self):
        image = make_image([0, 1, 200, 255], 2, 2)
        data = image.to_bytes("P5")
        self.assertTrue(data.startswith(b"P5\n2 2\n255\n"))
        parsed = parse_pgm(data)
        self.assertEqual(parsed.size, (2, 2))
        self.assertEqual(parsed.maxval, 255)
        self.assertEqual(parsed.magic, "P5")
        self.assertEqual(list(parsed.pixels), [0, 1, 200, 255])

    def test_p2_roundtrip_with_comments(self):
        data = (
            b"# a comment\n"
            b"P2\n"
            b"3 2\n"
            b"# maxval comment\n"
            b"100\n"
            b"1 2 3\n"
            b"4 5 100\n"
        )
        parsed = parse_pgm(data)
        self.assertEqual(parsed.magic, "P2")
        self.assertEqual(parsed.maxval, 100)
        self.assertEqual(list(parsed.pixels), [1, 2, 3, 4, 5, 100])
        # 再序列化后应能解析回同样的数据
        again = parse_pgm(parsed.to_bytes("P2"))
        self.assertEqual(list(again.pixels), list(parsed.pixels))

    def test_16bit_roundtrip(self):
        values = [0, 1, 32768, 65535]
        image = make_image(values, 2, 2, maxval=65535)
        data = image.to_bytes("P5")
        # 大端序存储
        self.assertEqual(data[-8:], b"\x00\x00\x00\x01\x80\x00\xff\xff")
        parsed = parse_pgm(data)
        self.assertEqual(list(parsed.pixels), values)
        self.assertEqual(parsed.maxval, 65535)

    def test_16bit_p2(self):
        image = make_image([0, 4096, 65535], 3, 1, maxval=65535)
        parsed = parse_pgm(image.to_bytes("P2"))
        self.assertEqual(list(parsed.pixels), [0, 4096, 65535])

    def test_crlf_after_maxval(self):
        data = b"P5\r\n2 1\r\n255\r\n\x10\x20"
        parsed = parse_pgm(data)
        self.assertEqual(list(parsed.pixels), [16, 32])

    def test_truncated_raster(self):
        with self.assertRaises(PGMError):
            parse_pgm(b"P5\n2 2\n255\n\x00\x01\x02")

    def test_bad_magic(self):
        with self.assertRaises(PGMError):
            parse_pgm(b"P3\n2 2\n255\n0 0 0 1 1 1")

    def test_pixel_out_of_range_p2(self):
        with self.assertRaises(PGMError):
            parse_pgm(b"P2\n1 1\n10\n11")

    def test_pixel_out_of_range_p5(self):
        with self.assertRaises(PGMError):
            parse_pgm(b"P5\n1 1\n10\n\x0b")

    def test_missing_raster(self):
        with self.assertRaises(PGMError):
            parse_pgm(b"P5\n1 1\n255\n")

    def test_negative_header(self):
        with self.assertRaises(PGMError):
            parse_pgm(b"P2\n-1 2\n255\n")

    def test_load_missing_file(self):
        with self.assertRaises(OSError):
            load_pgm("/nonexistent/file.pgm")


if __name__ == "__main__":
    unittest.main()
