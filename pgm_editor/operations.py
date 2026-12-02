"""对 :class:`~pgm_editor.pgm.PGMImage` 的像素级/几何操作。

所有函数都返回新的图像对象，不修改输入图像，便于支持撤销。
"""

from __future__ import annotations

import math
from array import array

from .pgm import PGMImage


# --------------------------------------------------------------------- 查找表
def _make_lut(maxval, func):
    """对 0..maxval 的每个取值生成映射表，结果自动夹在 0..maxval。"""
    lut = []
    for value in range(maxval + 1):
        out = int(func(value) + 0.5)
        if out < 0:
            out = 0
        elif out > maxval:
            out = maxval
        lut.append(out)
    return lut


def _apply_lut(image, lut):
    maxval = image.maxval
    if maxval < 256:
        table = bytes(lut)
        if len(table) < 256:
            table += bytes([lut[-1]]) * (256 - len(table))
        raw = array("B", image.pixels).tobytes().translate(table)
        pixels = array("H")
        pixels.extend(raw)
    else:
        pixels = array("H", (lut[v] for v in image.pixels))
    return PGMImage(image.width, image.height, maxval, pixels, image.magic)


# --------------------------------------------------------------------- 调色
def adjust_brightness(image, delta):
    """整体加上 ``delta``（可为负），结果裁剪到 0..maxval。"""
    delta = int(delta)
    if delta == 0:
        return image.copy()
    lut = _make_lut(image.maxval, lambda v: v + delta)
    return _apply_lut(image, lut)


def adjust_contrast(image, factor):
    """以中灰为中心调整对比度。``factor`` > 1 增强，< 1 减弱。"""
    factor = float(factor)
    if factor == 1.0:
        return image.copy()
    mid = image.maxval / 2.0
    lut = _make_lut(image.maxval, lambda v: (v - mid) * factor + mid)
    return _apply_lut(image, lut)


def gamma_correct(image, gamma):
    """伽马校正；``gamma`` > 1 变亮，< 1 变暗。"""
    gamma = float(gamma)
    if gamma <= 0:
        raise ValueError("gamma 必须为正数")
    if gamma == 1.0:
        return image.copy()
    maxval = image.maxval
    exponent = 1.0 / gamma
    lut = _make_lut(maxval, lambda v: maxval * ((v / maxval) ** exponent))
    return _apply_lut(image, lut)


def invert(image):
    """反色。"""
    lut = _make_lut(image.maxval, lambda v: image.maxval - v)
    return _apply_lut(image, lut)


def threshold(image, value):
    """二值化：>= ``value`` 的像素变为 maxval，其余变为 0。"""
    value = int(value)
    if not 0 <= value <= image.maxval:
        raise ValueError("阈值必须在 0..%d 之间" % image.maxval)
    lut = [0] * (image.maxval + 1)
    for v in range(value, image.maxval + 1):
        lut[v] = image.maxval
    return _apply_lut(image, lut)


def normalize(image):
    """自动拉伸到完整 0..maxval 范围。"""
    if not image.pixels:
        return image.copy()
    lo = min(image.pixels)
    hi = max(image.pixels)
    if hi <= lo:
        return image.copy()
    maxval = image.maxval
    span = hi - lo
    lut = _make_lut(maxval, lambda v: (v - lo) * maxval / span)
    return _apply_lut(image, lut)


# --------------------------------------------------------------------- 几何
def crop(image, x, y, width, height):
    """裁剪出 ``(x, y)`` 开始、宽高为 ``width``/``height`` 的区域。"""
    x = int(x)
    y = int(y)
    width = int(width)
    height = int(height)
    if width <= 0 or height <= 0:
        raise ValueError("裁剪宽高必须为正数")
    if x < 0 or y < 0 or x + width > image.width or y + height > image.height:
        raise ValueError("裁剪区域超出图像范围")
    src_w = image.width
    pixels = array("H")
    for row in range(y, y + height):
        base = row * src_w + x
        pixels.extend(image.pixels[base : base + width])
    return PGMImage(width, height, image.maxval, pixels, image.magic)


def resize(image, width, height, method="nearest"):
    """缩放到新尺寸。``method`` 为 ``"nearest"`` 或 ``"bilinear"``。"""
    width = int(width)
    height = int(height)
    if width <= 0 or height <= 0:
        raise ValueError("缩放后的宽高必须为正数")
    method = str(method).lower()
    if method not in ("nearest", "bilinear"):
        raise ValueError("不支持的缩放方法：%r" % (method,))
    if width == image.width and height == image.height:
        return image.copy()
    if method == "nearest":
        pixels = _resize_nearest(image, width, height)
    else:
        pixels = _resize_bilinear(image, width, height)
    return PGMImage(width, height, image.maxval, pixels, image.magic)


def _resize_nearest(image, width, height):
    src = image.pixels
    src_w = image.width
    src_h = image.height
    xmap = [min(src_w - 1, int((x + 0.5) * src_w / width)) for x in range(width)]
    out = array("H")
    if width == src_w:
        for y in range(height):
            sy = min(src_h - 1, int((y + 0.5) * src_h / height))
            base = sy * src_w
            out.extend(src[base : base + src_w])
        return out
    for y in range(height):
        sy = min(src_h - 1, int((y + 0.5) * src_h / height))
        base = sy * src_w
        out.extend(src[base + x] for x in xmap)
    return out


def _resize_bilinear(image, width, height):
    src = image.pixels
    src_w = image.width
    src_h = image.height
    # 预先计算每列/每行的源坐标与插值权重
    x0s = []
    x1s = []
    txs = []
    for x in range(width):
        fx = (x + 0.5) * src_w / width - 0.5
        x0 = int(math.floor(fx))
        tx = fx - x0
        x0 = min(max(x0, 0), src_w - 1)
        x1 = min(x0 + 1, src_w - 1)
        x0s.append(x0)
        x1s.append(x1)
        txs.append(tx)
    out = array("H")
    for y in range(height):
        fy = (y + 0.5) * src_h / height - 0.5
        y0 = int(math.floor(fy))
        ty = fy - y0
        y0 = min(max(y0, 0), src_h - 1)
        y1 = min(y0 + 1, src_h - 1)
        row0 = y0 * src_w
        row1 = y1 * src_w
        inv_ty = 1.0 - ty
        for x in range(width):
            x0 = x0s[x]
            x1 = x1s[x]
            tx = txs[x]
            inv_tx = 1.0 - tx
            top = inv_tx * src[row0 + x0] + tx * src[row0 + x1]
            bottom = inv_tx * src[row1 + x0] + tx * src[row1 + x1]
            out.append(int(inv_ty * top + ty * bottom + 0.5))
    return out


def flip_horizontal(image):
    """水平翻转（左右镜像）。"""
    src = image.pixels
    width = image.width
    out = array("H")
    for y in range(image.height):
        row = src[y * width : (y + 1) * width]
        row.reverse()
        out.extend(row)
    return PGMImage(image.width, image.height, image.maxval, out, image.magic)


def flip_vertical(image):
    """垂直翻转（上下镜像）。"""
    src = image.pixels
    width = image.width
    out = array("H")
    for y in range(image.height - 1, -1, -1):
        out.extend(src[y * width : (y + 1) * width])
    return PGMImage(image.width, image.height, image.maxval, out, image.magic)


def rotate_90_cw(image):
    """顺时针旋转 90°。"""
    src = image.pixels
    width = image.width
    out = array("H")
    # 每一列自下而上就是目标的一行
    for x in range(width):
        column = src[x::width]
        column.reverse()
        out.extend(column)
    return PGMImage(image.height, image.width, image.maxval, out, image.magic)


def rotate_90_ccw(image):
    """逆时针旋转 90°。"""
    src = image.pixels
    width = image.width
    out = array("H")
    for x in range(width - 1, -1, -1):
        out.extend(src[x::width])
    return PGMImage(image.height, image.width, image.maxval, out, image.magic)


def rotate_180(image):
    """旋转 180°。"""
    pixels = array("H", image.pixels)
    pixels.reverse()
    return PGMImage(image.width, image.height, image.maxval, pixels, image.magic)
