"""批量处理：把一组调整/几何操作应用到多张 PGM，并转换输出格式。"""

from __future__ import annotations

import os
from dataclasses import dataclass

from . import operations as ops
from .pgm import load_pgm
from .png import write_png

FORMAT_KEEP = "keep"
FORMAT_P2 = "P2"
FORMAT_P5 = "P5"
FORMAT_PNG = "PNG"


@dataclass
class BatchOptions:
    """批量/对话框共用的处理选项。

    亮度、阈值都用相对于 maxval 的百分比表示，这样不同 maxval 的文件
    也能共用同一套参数。
    """

    brightness_pct: float = 0.0
    contrast: float = 1.0
    gamma: float = 1.0
    invert: bool = False
    threshold_pct: float = None
    resize: tuple = None  # (width, height) 或 None
    resize_method: str = "nearest"
    out_format: str = FORMAT_KEEP


def apply_pipeline(image, options):
    """按固定顺序应用调色、二值化与缩放。"""
    if options.brightness_pct:
        delta = int(round(options.brightness_pct / 100.0 * image.maxval))
        image = ops.adjust_brightness(image, delta)
    if options.contrast != 1.0:
        image = ops.adjust_contrast(image, options.contrast)
    if options.gamma != 1.0:
        image = ops.gamma_correct(image, options.gamma)
    if options.invert:
        image = ops.invert(image)
    if options.threshold_pct is not None:
        value = int(round(options.threshold_pct / 100.0 * image.maxval))
        value = max(0, min(image.maxval, value))
        image = ops.threshold(image, value)
    if options.resize is not None:
        width, height = options.resize
        image = ops.resize(image, width, height, options.resize_method)
    return image


def output_path(source, out_dir, extension):
    """为 ``source`` 在 ``out_dir`` 下生成不覆盖原文件的输出路径。"""
    stem = os.path.splitext(os.path.basename(source))[0]
    candidate = os.path.join(out_dir, stem + extension)
    if os.path.abspath(candidate) == os.path.abspath(source):
        candidate = os.path.join(out_dir, stem + "_out" + extension)
    return candidate


def process_file(source, options, out_dir):
    """处理单个文件并保存，返回输出路径。"""
    image = load_pgm(source)
    image = apply_pipeline(image, options)
    if options.out_format == FORMAT_PNG:
        target = output_path(source, out_dir, ".png")
        write_png(target, image)
    elif options.out_format in (FORMAT_P2, FORMAT_P5):
        target = output_path(source, out_dir, ".pgm")
        image.save(target, options.out_format)
    else:  # 保持原格式
        target = output_path(source, out_dir, ".pgm")
        image.save(target, image.magic)
    return target


def run_batch(paths, options, out_dir, progress=None):
    """挨个处理文件，返回 ``[(源文件, 输出文件或 None, 错误信息或 None), ...]``。"""
    results = []
    total = len(paths)
    for index, source in enumerate(paths, 1):
        try:
            target = process_file(source, options, out_dir)
            results.append((source, target, None))
        except Exception as exc:  # 单个文件失败不影响其它文件
            results.append((source, None, str(exc)))
        if progress is not None:
            progress(index, total, results[-1])
    return results
