"""GUI 冒烟测试：在无显示环境下自动跳过。"""

import os
import tkinter as tk
import unittest
from array import array
from types import SimpleNamespace
from unittest import mock

from pgm_editor.pgm import PGMImage


def _has_display():
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    try:
        root = tk.Tk()
    except tk.TclError:
        return False
    root.destroy()
    return True


@unittest.skipUnless(_has_display(), "没有可用的图形显示")
class GUISmokeTest(unittest.TestCase):
    def setUp(self):
        from pgm_editor.gui import PGMEditorApp

        self.app = PGMEditorApp()
        self.app.withdraw()
        # 固定一个虚拟视口，避免依赖真实窗口映射后的尺寸
        self.app._canvas_size = lambda: (400, 300)
        values = [((x * 7 + y * 13) % 256) for y in range(24) for x in range(32)]
        image = PGMImage(32, 24, 255, array("H", values))
        self.app._set_image(image, None, fit=True)
        self.app.render()

    def tearDown(self):
        self.app.destroy()

    def _canvas_point(self, ix, iy):
        view = self.app._view
        # 取像素中心，避免非整数缩放下的取整偏差
        return (view["offx"] + int((ix + 0.5) * view["zoom"]) - view["vx"],
                view["offy"] + int((iy + 0.5) * view["zoom"]) - view["vy"])

    def _event(self, x, y, num=1):
        return SimpleNamespace(x=x, y=y, state=0, num=num)

    def test_render_produces_photo(self):
        self.assertIsNotNone(self.app.photo)
        self.assertGreater(self.app._view["dw"], 1)
        self.assertGreater(self.app._view["dh"], 1)
        self.assertEqual(self.app.photo.width(), self.app._view["dw"])
        self.assertEqual(self.app.photo.height(), self.app._view["dh"])

    def test_paint_stroke_and_undo(self):
        self.app.tool.set("brush")
        self.app.brush_value.set(42)
        start = self._canvas_point(2, 2)
        end = self._canvas_point(6, 5)
        self.app._on_left_press(self._event(*start))
        self.app._on_canvas_motion(self._event(*end))
        self.app._on_left_release(self._event(*end))
        self.assertEqual(self.app.image.get(2, 2), 42)
        self.assertEqual(self.app.image.get(6, 5), 42)
        self.assertEqual(len(self.app.undo_stack), 1)
        self.app.undo()
        self.assertNotEqual(self.app.image.get(2, 2), 42)

    @mock.patch("pgm_editor.gui.messagebox.askyesno", return_value=True)
    def test_crop_tool(self, _ask):
        self.app.render()
        self.app.tool.set("crop")
        start = self._canvas_point(4, 3)
        end = self._canvas_point(13, 10)
        self.app._on_left_press(self._event(*start))
        self.app._on_canvas_motion(self._event(*end))
        self.app._on_left_release(self._event(*end))
        self.assertEqual(self.app.image.size, (10, 8))
        self.assertEqual(len(self.app.undo_stack), 1)

    def test_eraser_sets_white(self):
        self.assertNotEqual(self.app.image.get(3, 3), 255)
        self.app.tool.set("eraser")
        point = self._canvas_point(3, 3)
        self.app._on_left_press(self._event(*point))
        self.app._on_left_release(self._event(*point))
        self.assertEqual(self.app.image.get(3, 3), 255)
        self.assertEqual(len(self.app.undo_stack), 1)

    def test_16bit_paint(self):
        image = PGMImage(20, 20, 65535, array("H", [1234] * 400))
        self.app._set_image(image, None, fit=True)
        self.app.render()
        self.app._stroke_value = 40000
        self.assertTrue(self.app._paint_pixel(0, 0))
        self.assertEqual(self.app.image.pixels[0], 40000)
        self.assertEqual(self.app._display[0], 156)  # 40000/65535*255 ≈ 155.6
        # 16 位图的“擦除”应置为 maxval（白色）
        self.app.tool.set("eraser")
        point = self._canvas_point(1, 1)
        self.app._on_left_press(self._event(*point))
        self.app._on_left_release(self._event(*point))
        self.assertEqual(self.app.image.pixels[21], 65535)

    def test_apply_operation_and_undo(self):
        self.app._apply_operation(lambda img: img.copy(), "无操作")
        self.assertEqual(len(self.app.undo_stack), 1)
        self.app.undo()
        self.assertEqual(len(self.app.undo_stack), 0)
        self.app.redo()
        self.assertEqual(len(self.app.undo_stack), 1)

    def test_zoom_and_fit(self):
        self.app.actual_size()
        self.assertEqual(self.app.zoom, 1.0)
        self.app._zoom_step(1)
        self.assertGreater(self.app.zoom, 1.0)
        self.app.fit_to_window()
        self.assertGreater(self.app.zoom, 0)


if __name__ == "__main__":
    unittest.main()
