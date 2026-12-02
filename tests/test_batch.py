import os
import tempfile
import unittest
from array import array

from pgm_editor.batch import (
    FORMAT_KEEP,
    FORMAT_P2,
    FORMAT_P5,
    FORMAT_PNG,
    BatchOptions,
    apply_pipeline,
    output_path,
    process_file,
    run_batch,
)
from pgm_editor.pgm import PGMImage, load_pgm
from pgm_editor.png import png_info


def image(values, width, height, maxval=255, magic="P5"):
    return PGMImage(width, height, maxval, array("H", values), magic)


class PipelineTest(unittest.TestCase):
    def test_empty_pipeline_is_noop(self):
        img = image([0, 1, 2, 3], 2, 2)
        out = apply_pipeline(img, BatchOptions())
        self.assertEqual(list(out.pixels), [0, 1, 2, 3])

    def test_brightness_percentage_scales_with_maxval(self):
        img = image([0, 100, 1000], 3, 1, maxval=1000)
        out = apply_pipeline(img, BatchOptions(brightness_pct=10.0))
        self.assertEqual(list(out.pixels), [100, 200, 1000])

    def test_threshold_percentage(self):
        img = image([0, 49, 50, 100], 4, 1, maxval=100)
        out = apply_pipeline(img, BatchOptions(threshold_pct=50.0))
        self.assertEqual(list(out.pixels), [0, 0, 100, 100])

    def test_invert_and_resize(self):
        img = image([0, 255], 2, 1)
        out = apply_pipeline(img, BatchOptions(invert=True, resize=(2, 2)))
        self.assertEqual(out.size, (2, 2))
        self.assertEqual(list(out.pixels), [255, 0, 255, 0])


class FileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "source.pgm")
        image([0, 128, 255, 64], 2, 2, magic="P2").save(self.src)

    def tearDown(self):
        self.tmp.cleanup()

    def test_process_keep_format(self):
        out_dir = os.path.join(self.tmp.name, "out")
        os.makedirs(out_dir)
        target = process_file(self.src, BatchOptions(brightness_pct=10), out_dir)
        self.assertTrue(os.path.exists(target))
        parsed = load_pgm(target)
        self.assertEqual(parsed.magic, "P2")
        self.assertEqual(list(parsed.pixels), [26, 154, 255, 90])

    def test_process_to_p5_and_png(self):
        out_dir = os.path.join(self.tmp.name, "out")
        os.makedirs(out_dir)
        target = process_file(self.src, BatchOptions(out_format=FORMAT_P5), out_dir)
        self.assertEqual(load_pgm(target).magic, "P5")
        target = process_file(self.src, BatchOptions(out_format=FORMAT_PNG), out_dir)
        self.assertTrue(target.endswith(".png"))
        with open(target, "rb") as fh:
            width, height, bit_depth, _, _ = png_info(fh.read())
        self.assertEqual((width, height, bit_depth), (2, 2, 8))

    def test_process_to_p2_from_p5(self):
        out_dir = os.path.join(self.tmp.name, "out")
        os.makedirs(out_dir)
        p5 = os.path.join(self.tmp.name, "binary.pgm")
        image([1, 2, 3, 4], 2, 2, magic="P5").save(p5)
        target = process_file(p5, BatchOptions(out_format=FORMAT_P2), out_dir)
        self.assertEqual(load_pgm(target).magic, "P2")

    def test_output_path_avoids_overwrite(self):
        target = output_path(self.src, self.tmp.name, ".pgm")
        self.assertNotEqual(os.path.abspath(target), os.path.abspath(self.src))
        self.assertTrue(target.endswith("source_out.pgm"))

    def test_run_batch_reports_errors(self):
        missing = os.path.join(self.tmp.name, "missing.pgm")
        out_dir = os.path.join(self.tmp.name, "out")
        os.makedirs(out_dir)
        results = run_batch([self.src, missing], BatchOptions(), out_dir)
        self.assertIsNotNone(results[0][1])
        self.assertIsNone(results[1][1])
        self.assertTrue(results[1][2])

    def test_run_batch_progress(self):
        calls = []
        out_dir = os.path.join(self.tmp.name, "out")
        os.makedirs(out_dir)
        run_batch([self.src], BatchOptions(), out_dir,
                  progress=lambda done, total, result: calls.append((done, total)))
        self.assertEqual(calls, [(1, 1)])


if __name__ == "__main__":
    unittest.main()
