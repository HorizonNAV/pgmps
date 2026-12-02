import unittest
from array import array

from pgm_editor import operations as ops
from pgm_editor.pgm import PGMImage


def image(values, width, height, maxval=255):
    return PGMImage(width, height, maxval, array("H", values))


class ColorTest(unittest.TestCase):
    def test_brightness_clamps(self):
        src = image([0, 100, 230, 255], 4, 1)
        out = ops.adjust_brightness(src, 40)
        self.assertEqual(list(out.pixels), [40, 140, 255, 255])
        out = ops.adjust_brightness(src, -50)
        self.assertEqual(list(out.pixels), [0, 50, 180, 205])

    def test_brightness_zero_copies(self):
        src = image([1, 2, 3, 4], 2, 2)
        out = ops.adjust_brightness(src, 0)
        self.assertIsNot(out, src)
        self.assertEqual(list(out.pixels), [1, 2, 3, 4])

    def test_contrast(self):
        src = image([0, 64, 128, 192, 255], 5, 1)
        out = ops.adjust_contrast(src, 2.0)
        self.assertEqual(list(out.pixels), [0, 1, 129, 255, 255])

    def test_16bit_lut(self):
        src = image([0, 30000, 65535], 3, 1, maxval=65535)
        out = ops.invert(src)
        self.assertEqual(list(out.pixels), [65535, 35535, 0])

    def test_threshold(self):
        src = image([0, 99, 100, 200], 2, 2)
        out = ops.threshold(src, 100)
        self.assertEqual(list(out.pixels), [0, 0, 255, 255])
        with self.assertRaises(ValueError):
            ops.threshold(src, 256)

    def test_gamma(self):
        src = image([0, 128, 255], 3, 1)
        same = ops.gamma_correct(src, 1.0)
        self.assertEqual(list(same.pixels), [0, 128, 255])
        brighter = ops.gamma_correct(src, 2.0)
        self.assertGreater(brighter.pixels[1], 128)
        darker = ops.gamma_correct(src, 0.5)
        self.assertLess(darker.pixels[1], 128)

    def test_normalize(self):
        src = image([10, 60, 110], 3, 1)
        out = ops.normalize(src)
        self.assertEqual(list(out.pixels), [0, 128, 255])

    def test_magic_preserved(self):
        src = PGMImage(2, 1, 255, array("H", [0, 1]), magic="P2")
        self.assertEqual(ops.invert(src).magic, "P2")


class GeometryTest(unittest.TestCase):
    def setUp(self):
        self.src = image(list(range(12)), 4, 3)

    def test_crop(self):
        out = ops.crop(self.src, 1, 1, 2, 2)
        self.assertEqual(out.size, (2, 2))
        self.assertEqual(list(out.pixels), [5, 6, 9, 10])
        with self.assertRaises(ValueError):
            ops.crop(self.src, 3, 2, 2, 2)

    def test_resize_identity(self):
        out = ops.resize(self.src, 4, 3)
        self.assertEqual(list(out.pixels), list(self.src.pixels))

    def test_resize_nearest(self):
        small = image([0, 255, 128, 64], 2, 2)
        out = ops.resize(small, 4, 4, "nearest")
        self.assertEqual(out.size, (4, 4))
        self.assertEqual(out.get(0, 0), 0)
        self.assertEqual(out.get(3, 0), 255)
        self.assertEqual(out.get(0, 3), 128)
        self.assertEqual(out.get(3, 3), 64)

    def test_resize_bilinear_uniform(self):
        uniform = image([77] * 4, 2, 2)
        out = ops.resize(uniform, 5, 7, "bilinear")
        self.assertEqual(set(out.pixels), {77})

    def test_resize_invalid(self):
        with self.assertRaises(ValueError):
            ops.resize(self.src, 0, 10)
        with self.assertRaises(ValueError):
            ops.resize(self.src, 10, 10, "lanczos")

    def test_rotate_90_cw(self):
        out = ops.rotate_90_cw(self.src)
        self.assertEqual(out.size, (3, 4))
        # 原图：
        # 0 1 2 3
        # 4 5 6 7
        # 8 9 10 11
        # 顺时针后：
        # 8 4 0
        # 9 5 1
        # 10 6 2
        # 11 7 3
        self.assertEqual(list(out.pixels), [8, 4, 0, 9, 5, 1, 10, 6, 2, 11, 7, 3])

    def test_rotate_ccw_inverse(self):
        out = ops.rotate_90_ccw(ops.rotate_90_cw(self.src))
        self.assertEqual(list(out.pixels), list(self.src.pixels))

    def test_rotate_180(self):
        out = ops.rotate_180(self.src)
        self.assertEqual(list(out.pixels), list(reversed(self.src.pixels)))

    def test_flips(self):
        horizontal = ops.flip_horizontal(self.src)
        self.assertEqual(list(horizontal.pixels), [3, 2, 1, 0, 7, 6, 5, 4, 11, 10, 9, 8])
        vertical = ops.flip_vertical(self.src)
        self.assertEqual(list(vertical.pixels), [8, 9, 10, 11, 4, 5, 6, 7, 0, 1, 2, 3])
        self.assertEqual(
            list(ops.flip_horizontal(ops.flip_horizontal(self.src)).pixels),
            list(self.src.pixels),
        )


if __name__ == "__main__":
    unittest.main()
