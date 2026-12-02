"""Netpbm PGM（P2/P5）灰度图像的读取与写入。

内部像素统一用 ``array('H')`` 保存（0 到 maxval），一行接一行存储。
"""

from __future__ import annotations

import sys
from array import array

_WS = frozenset(b" \t\r\n\v\f")
_COMMENT = ord("#")


class PGMError(ValueError):
    """PGM 格式错误。"""


class PGMImage:
    """一张 PGM 灰度图。

    :param width: 宽度（像素）
    :param height: 高度（像素）
    :param maxval: 最大灰度值（1..65535）
    :param pixels: 像素序列，长度必须为 ``width * height``
    :param magic: ``"P2"``（ASCII）或 ``"P5"``（二进制）
    """

    __slots__ = ("width", "height", "maxval", "pixels", "magic")

    def __init__(self, width, height, maxval, pixels, magic="P5"):
        width = int(width)
        height = int(height)
        maxval = int(maxval)
        if width <= 0 or height <= 0:
            raise ValueError("图像宽高必须为正整数")
        if not 1 <= maxval <= 65535:
            raise ValueError("maxval 必须在 1..65535 之间")
        magic = str(magic).upper()
        if magic not in ("P2", "P5"):
            raise ValueError("magic 必须是 P2 或 P5")
        if not isinstance(pixels, array) or pixels.typecode != "H":
            pixels = array("H", pixels)
        if len(pixels) != width * height:
            raise ValueError(
                "像素数量 %d 与宽高 %d×%d 不符" % (len(pixels), width, height)
            )
        self.width = width
        self.height = height
        self.maxval = maxval
        self.pixels = pixels
        self.magic = magic

    # ------------------------------------------------------------------ 基本操作
    @property
    def size(self):
        return self.width, self.height

    def copy(self):
        return PGMImage(
            self.width, self.height, self.maxval, array("H", self.pixels), self.magic
        )

    def get(self, x, y):
        return self.pixels[y * self.width + x]

    def set(self, x, y, value):
        value = int(value)
        if not 0 <= value <= self.maxval:
            raise ValueError("像素值必须在 0..%d 之间" % self.maxval)
        self.pixels[y * self.width + x] = value

    def to_8bit_bytes(self):
        """返回按 0..255 缩放后的逐像素字节串（供显示/PNG 使用）。"""
        if self.maxval == 255:
            return array("B", self.pixels).tobytes()
        scale = 255.0 / self.maxval
        return array(
            "B", (min(255, int(v * scale + 0.5)) for v in self.pixels)
        ).tobytes()

    def to_8bit_bytearray(self):
        return bytearray(self.to_8bit_bytes())

    # ------------------------------------------------------------------ 序列化
    def to_bytes(self, magic=None):
        """序列化成 PGM 文件内容。

        :param magic: 输出格式，默认沿用图像的 ``magic``。
        """
        magic = str(magic or self.magic).upper()
        if magic == "P5":
            return self._to_p5()
        if magic == "P2":
            return self._to_p2()
        raise ValueError("不支持的格式：%r" % (magic,))

    def _to_p5(self):
        header = b"P5\n%d %d\n%d\n" % (self.width, self.height, self.maxval)
        if self.maxval < 256:
            raster = array("B", self.pixels).tobytes()
        else:
            tmp = array("H", self.pixels)
            if sys.byteorder == "little":
                tmp.byteswap()
            raster = tmp.tobytes()
        return header + raster

    def _to_p2(self):
        out = bytearray(b"P2\n%d %d\n%d\n" % (self.width, self.height, self.maxval))
        line = []
        line_len = 0
        for value in self.pixels:
            token = str(value)
            extra = len(token) + (1 if line else 0)
            if line and line_len + extra > 70:
                out += " ".join(line).encode("ascii") + b"\n"
                line = []
                line_len = 0
                extra = len(token)
            line.append(token)
            line_len += extra
        if line:
            out += " ".join(line).encode("ascii") + b"\n"
        return bytes(out)

    def save(self, path, magic=None):
        with open(path, "wb") as fh:
            fh.write(self.to_bytes(magic))

    def __repr__(self):
        return "PGMImage(%d×%d, maxval=%d, %s)" % (
            self.width,
            self.height,
            self.maxval,
            self.magic,
        )


def parse_pgm(data):
    """把 PGM 文件内容解析成 :class:`PGMImage`。"""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("parse_pgm 需要 bytes 类型的数据")
    data = bytes(data)
    total = len(data)
    pos = 0

    def skip_ws_comments():
        nonlocal pos
        while pos < total:
            ch = data[pos]
            if ch in _WS:
                pos += 1
            elif ch == _COMMENT:
                while pos < total and data[pos] not in (10, 13):
                    pos += 1
            else:
                return

    def read_token():
        nonlocal pos
        skip_ws_comments()
        start = pos
        while pos < total and data[pos] not in _WS and data[pos] != _COMMENT:
            pos += 1
        if start == pos:
            raise PGMError("头部意外结束")
        return data[start:pos]

    magic = read_token()
    if magic not in (b"P2", b"P5"):
        raise PGMError("不是 PGM 文件（头部为 %r）" % magic[:8])
    magic = magic.decode("ascii")

    def read_int(name):
        token = read_token()
        try:
            return int(token)
        except ValueError:
            raise PGMError("%s 不是合法数字：%r" % (name, token[:20])) from None

    width = read_int("宽度")
    height = read_int("高度")
    maxval = read_int("maxval")
    if width <= 0 or height <= 0:
        raise PGMError("图像宽高必须为正整数（收到 %d×%d）" % (width, height))
    if not 1 <= maxval <= 65535:
        raise PGMError("maxval 必须在 1..65535 之间（收到 %d）" % maxval)
    count = width * height

    if magic == "P2":
        if count > total:
            raise PGMError("像素数量 %d 明显超过文件大小，文件可能已损坏" % count)
        values = array("H")
        for _ in range(count):
            value = read_int("像素值")
            if not 0 <= value <= maxval:
                raise PGMError("像素值 %d 超出 0..%d" % (value, maxval))
            values.append(value)
        return PGMImage(width, height, maxval, values, "P2")

    # P5：maxval 之后恰好一个空白字符，然后就是二进制光栅
    if pos >= total:
        raise PGMError("缺少二进制光栅数据")
    if data[pos] == 13 and pos + 1 < total and data[pos + 1] == 10:  # CRLF
        pos += 2
    elif data[pos] in _WS:
        pos += 1
    else:
        raise PGMError("maxval 与光栅之间缺少空白字符")
    bytes_per_pixel = 1 if maxval < 256 else 2
    needed = count * bytes_per_pixel
    raster = data[pos : pos + needed]
    if len(raster) < needed:
        raise PGMError(
            "光栅数据不完整（需要 %d 字节，实际 %d 字节）" % (needed, len(raster))
        )
    if bytes_per_pixel == 1:
        pixels = array("H")
        pixels.extend(raster)
    else:
        pixels = array("H")
        pixels.frombytes(raster)
        if sys.byteorder == "little":
            pixels.byteswap()
    if pixels and max(pixels) > maxval:
        raise PGMError("存在超过 maxval（%d）的像素值" % maxval)
    return PGMImage(width, height, maxval, pixels, "P5")


def load_pgm(path):
    """从文件读取 PGM。"""
    with open(path, "rb") as fh:
        return parse_pgm(fh.read())


def save_pgm(image, path, magic=None):
    """把图像写入文件。"""
    image.save(path, magic)
