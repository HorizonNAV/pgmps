"""用标准库把灰度 PGM 导出为 PNG（8 位或 16 位灰度）。"""

from __future__ import annotations

import struct
import zlib
from array import array

from .pgm import PGMImage

_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(tag, data):
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def encode_png(image):
    """把 :class:`PGMImage` 编码成 PNG 字节串。"""
    width = image.width
    height = image.height
    maxval = image.maxval
    if maxval < 256:
        bit_depth = 8
        raw = _scanlines_8bit(image)
    else:
        bit_depth = 16
        raw = _scanlines_16bit(image)
    ihdr = struct.pack(
        ">IIBBBBB", width, height, bit_depth, 0, 0, 0, 0
    )  # 灰度、无隔行
    idat = zlib.compress(bytes(raw), 9)
    return _SIGNATURE + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def write_png(path, image):
    with open(path, "wb") as fh:
        fh.write(encode_png(image))


def _scanlines_8bit(image):
    width = image.width
    maxval = image.maxval
    flat = array("B", image.pixels).tobytes()
    if maxval != 255:
        table = bytes(min(255, int(v * 255.0 / maxval + 0.5)) for v in range(maxval + 1))
        if len(table) < 256:
            table += bytes([table[-1]]) * (256 - len(table))
        flat = flat.translate(table)
    out = bytearray()
    for y in range(image.height):
        out.append(0)  # 过滤器类型：None
        out += flat[y * width : (y + 1) * width]
    return out


def _scanlines_16bit(image):
    width = image.width
    height = image.height
    maxval = image.maxval
    if maxval == 65535:
        lut = None
    else:
        lut = [int(v * 65535.0 / maxval + 0.5) for v in range(maxval + 1)]
    out = bytearray()
    pixels = image.pixels
    for y in range(height):
        out.append(0)
        for value in pixels[y * width : (y + 1) * width]:
            if lut is not None:
                value = lut[value]
            out += struct.pack(">H", value)
    return out


def png_info(data):
    """解析 PNG 的基本信息，主要供测试使用。

    返回 ``(width, height, bit_depth, color_type, idat)``。
    """
    if not data.startswith(_SIGNATURE):
        raise ValueError("不是 PNG 数据")
    pos = len(_SIGNATURE)
    width = height = bit_depth = color_type = None
    idat = b""
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        tag = data[pos + 4 : pos + 8]
        payload = data[pos + 8 : pos + 8 + length]
        if tag == b"IHDR":
            width, height, bit_depth, color_type = struct.unpack(">IIBB", payload[:10])
        elif tag == b"IDAT":
            idat += payload
        pos += 12 + length
    return width, height, bit_depth, color_type, idat


__all__ = ["encode_png", "write_png", "png_info", "PGMImage"]
