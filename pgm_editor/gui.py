"""PGM 修改器的 Tkinter 图形界面。"""

from __future__ import annotations

import math
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import operations as ops
from .batch import (
    FORMAT_KEEP,
    FORMAT_P2,
    FORMAT_P5,
    FORMAT_PNG,
    BatchOptions,
    apply_pipeline,
    run_batch,
)
from .pgm import load_pgm
from .png import write_png

ZOOM_LEVELS = [1 / 64, 1 / 32, 1 / 16, 1 / 8, 1 / 4, 1 / 2, 1.0,
               2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64]
CANVAS_BG = "#3a3a3a"
CURSORS = {
    "brush": "crosshair",
    "eraser": "crosshair",
    "pick": "tcross",
    "crop": "crosshair",
    "pan": "fleur",
}
TOOL_HINTS = {
    "brush": "左键拖动修改像素，值由下方滑块决定。",
    "eraser": "左键拖动把像素置为最大值（白色）。",
    "pick": "左键点击拾取该像素的灰度值。",
    "crop": "按住左键拖出矩形，松开后确认裁剪。",
    "pan": "左键拖动平移画面；中键/右键拖动也可平移。",
}
def _make_preview(image, side):
    """生成不超过 side×side 的预览图。"""
    width, height = image.size
    if width <= side and height <= side:
        return image.copy()
    scale = side / float(max(width, height))
    new_w = max(1, int(width * scale))
    new_h = max(1, int(height * scale))
    return ops.resize(image, new_w, new_h, "nearest")


def _pgm_display_data(image):
    return b"P5\n%d %d\n255\n" % (image.width, image.height) + image.to_8bit_bytes()


# ===================================================================== 主窗口
class PGMEditorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.geometry("1120x780")
        self.minsize(760, 500)

        self.image = None
        self.path = None
        self.dirty = False
        self.undo_stack = []
        self.redo_stack = []

        self.zoom = 1.0
        self.view_x = 0
        self.view_y = 0
        self._view = {"vx": 0, "vy": 0, "offx": 0, "offy": 0,
                      "zoom": 1.0, "dw": 0, "dh": 0}
        self.photo = None
        self._canvas_item = None
        self._display = None
        self._render_job = None
        self._status_job = None

        self.tool = tk.StringVar(value="brush")
        self.brush_value = tk.IntVar(value=0)
        self._stroke_snapshot = None
        self._stroke_label = None
        self._stroke_value = 0
        self._stroke_changed = False
        self._last_px = None
        self._pan_start = None
        self._crop_start = None

        self._build_menu()
        self._build_toolbar()
        self._build_statusbar()
        self._build_main()
        self._build_side_panel()
        self._bind_events()
        self._refresh_title()
        self._update_tool_state()
        self._update_history_menu()
        self.after(80, self.render)

    # ------------------------------------------------------------ 界面搭建
    def _build_menu(self):
        menubar = tk.Menu(self)

        self.file_menu = tk.Menu(menubar, tearoff=False)
        self.file_menu.add_command(label="打开…", accelerator="Ctrl+O",
                                   command=self.open_image)
        self.file_menu.add_command(label="保存", accelerator="Ctrl+S",
                                   command=self.save_image)
        self.file_menu.add_command(label="另存为…", accelerator="Ctrl+Shift+S",
                                   command=self.save_image_as)
        self.file_menu.add_separator()
        self.file_menu.add_command(label="导出 PNG…", command=self.export_png)
        self.file_menu.add_command(label="批量处理…", command=self.open_batch_dialog)
        self.file_menu.add_separator()
        self.file_menu.add_command(label="退出", command=self.close_app)
        menubar.add_cascade(label="文件", menu=self.file_menu)

        self.edit_menu = tk.Menu(menubar, tearoff=False)
        self.edit_menu.add_command(label="撤销", accelerator="Ctrl+Z",
                                   command=self.undo)
        self.edit_menu.add_command(label="重做", accelerator="Ctrl+Y",
                                   command=self.redo)
        self.edit_menu.add_separator()
        self.edit_menu.add_command(label="取消裁剪选区", accelerator="Esc",
                                   command=self._cancel_crop)
        menubar.add_cascade(label="编辑", menu=self.edit_menu)

        self.image_menu = tk.Menu(menubar, tearoff=False)
        self.image_menu.add_command(label="调整（亮度/对比度/伽马/二值化）…",
                                    command=self.open_adjust_dialog)
        self.image_menu.add_command(label="缩放…", command=self.open_resize_dialog)
        self.image_menu.add_command(label="自动拉伸（自动色阶）",
                                    command=self.normalize_image)
        self.image_menu.add_separator()
        self.image_menu.add_command(label="顺时针旋转 90°",
                                    command=lambda: self._rotate(90))
        self.image_menu.add_command(label="逆时针旋转 90°",
                                    command=lambda: self._rotate(-90))
        self.image_menu.add_command(label="旋转 180°",
                                    command=lambda: self._rotate(180))
        self.image_menu.add_separator()
        self.image_menu.add_command(label="水平翻转", command=self._flip_h)
        self.image_menu.add_command(label="垂直翻转", command=self._flip_v)
        menubar.add_cascade(label="图像", menu=self.image_menu)

        view_menu = tk.Menu(menubar, tearoff=False)
        view_menu.add_command(label="放大", accelerator="Ctrl++",
                              command=lambda: self._zoom_step(1))
        view_menu.add_command(label="缩小", accelerator="Ctrl+-",
                              command=lambda: self._zoom_step(-1))
        view_menu.add_command(label="实际大小 (1:1)", accelerator="Ctrl+0",
                              command=self.actual_size)
        view_menu.add_command(label="适应窗口", accelerator="Ctrl+F",
                              command=self.fit_to_window)
        menubar.add_cascade(label="视图", menu=view_menu)

        help_menu = tk.Menu(menubar, tearoff=False)
        help_menu.add_command(label="使用说明", command=self.show_help)
        help_menu.add_command(label="关于", command=self.show_about)
        menubar.add_cascade(label="帮助", menu=help_menu)

        self.config(menu=menubar)

    def _build_toolbar(self):
        bar = ttk.Frame(self, padding=(6, 6, 6, 2))
        bar.pack(fill="x")

        def add(text, command):
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=2)

        add("打开", self.open_image)
        add("保存", self.save_image)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=6)
        add("撤销", self.undo)
        add("重做", self.redo)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=6)
        add("放大", lambda: self._zoom_step(1))
        add("缩小", lambda: self._zoom_step(-1))
        add("1:1", self.actual_size)
        add("适应", self.fit_to_window)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=6)
        add("调整…", self.open_adjust_dialog)
        add("批量处理…", self.open_batch_dialog)

    def _build_statusbar(self):
        self.status = tk.Label(self, text="", anchor="w", relief="sunken",
                               bd=1, padx=8, pady=3)
        self.status.pack(side="bottom", fill="x")

    def _build_main(self):
        self.main = ttk.Frame(self, padding=(6, 4, 6, 6))
        self.main.pack(fill="both", expand=True)
        self.main.columnconfigure(1, weight=1)
        self.main.rowconfigure(0, weight=1)

        canvas_frame = ttk.Frame(self.main)
        canvas_frame.grid(row=0, column=1, sticky="nsew")
        canvas_frame.rowconfigure(0, weight=1)
        canvas_frame.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(canvas_frame, bg=CANVAS_BG, highlightthickness=0,
                                takefocus=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")

        self.vbar = ttk.Scrollbar(canvas_frame, orient="vertical",
                                  command=self._on_vscroll)
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.hbar = ttk.Scrollbar(canvas_frame, orient="horizontal",
                                  command=self._on_hscroll)
        self.hbar.grid(row=1, column=0, sticky="ew")

    def _build_side_panel(self):
        side = ttk.Frame(self.main, width=228)
        side.grid(row=0, column=0, sticky="nsw", padx=(0, 8))
        side.grid_propagate(False)

        tools = ttk.LabelFrame(side, text="工具", padding=8)
        tools.pack(fill="x", pady=(0, 6))
        for label, value in (("画笔", "brush"), ("橡皮（置白）", "eraser"),
                             ("取色", "pick"), ("裁剪", "crop"), ("平移", "pan")):
            ttk.Radiobutton(tools, text=label, value=value, variable=self.tool,
                            command=self._update_tool_state).pack(anchor="w")
        self.tool_hint = ttk.Label(tools, text="", foreground="#666",
                                   wraplength=185, justify="left")
        self.tool_hint.pack(anchor="w", pady=(6, 0))

        brush = ttk.LabelFrame(side, text="画笔灰度值", padding=8)
        brush.pack(fill="x", pady=(0, 6))
        self.brush_scale = tk.Scale(brush, from_=0, to=255, orient="horizontal",
                                    variable=self.brush_value, showvalue=True,
                                    resolution=1, highlightthickness=0)
        self.brush_scale.pack(fill="x")
        ttk.Label(brush, text="取色工具可拾取像素值", foreground="#666").pack(anchor="w")

        zoom_frame = ttk.LabelFrame(side, text="缩放", padding=8)
        zoom_frame.pack(fill="x", pady=(0, 6))
        self.zoom_label = ttk.Label(zoom_frame, text="100%")
        self.zoom_label.pack(anchor="w", pady=(0, 4))
        grid = ttk.Frame(zoom_frame)
        grid.pack(fill="x")
        for index, (text, command) in enumerate((
                ("放大", lambda: self._zoom_step(1)),
                ("缩小", lambda: self._zoom_step(-1)),
                ("1:1", self.actual_size),
                ("适应", self.fit_to_window))):
            ttk.Button(grid, text=text, command=command).grid(
                row=index // 2, column=index % 2, sticky="ew", padx=2, pady=2)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        info = ttk.LabelFrame(side, text="图像信息", padding=8)
        info.pack(fill="x")
        self.info_labels = {}
        for key in ("文件", "尺寸", "最大值", "格式"):
            row = ttk.Frame(info)
            row.pack(fill="x", anchor="w")
            ttk.Label(row, text=key + "：").pack(side="left")
            value_label = ttk.Label(row, text="—", wraplength=150,
                                    justify="left")
            value_label.pack(side="left", fill="x", expand=True)
            self.info_labels[key] = value_label

    def _bind_events(self):
        self.bind("<Control-o>", lambda e: self.open_image())
        self.bind("<Control-s>", lambda e: self.save_image())
        self.bind("<Control-Shift-S>", lambda e: self.save_image_as())
        self.bind("<Control-Shift-s>", lambda e: self.save_image_as())
        self.bind("<Control-z>", lambda e: self.undo())
        self.bind("<Control-y>", lambda e: self.redo())
        self.bind("<Control-Shift-Z>", lambda e: self.redo())
        self.bind("<Control-Shift-z>", lambda e: self.redo())
        for sequence in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            self.bind(sequence, lambda e: self._zoom_step(1))
        for sequence in ("<Control-minus>", "<Control-KP_Subtract>"):
            self.bind(sequence, lambda e: self._zoom_step(-1))
        self.bind("<Control-0>", lambda e: self.actual_size())
        self.bind("<Control-f>", lambda e: self.fit_to_window())
        self.bind("<Escape>", self._cancel_crop)
        self.protocol("WM_DELETE_WINDOW", self.close_app)

        self.canvas.bind("<Button-1>", self._on_left_press)
        self.canvas.bind("<B1-Motion>", self._on_canvas_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_left_release)
        self.canvas.bind("<Button-2>", self._on_pan_start)
        self.canvas.bind("<B2-Motion>", self._on_canvas_motion)
        self.canvas.bind("<ButtonRelease-2>", self._on_pan_end)
        self.canvas.bind("<Button-3>", self._on_pan_start)
        self.canvas.bind("<B3-Motion>", self._on_canvas_motion)
        self.canvas.bind("<ButtonRelease-3>", self._on_pan_end)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Configure>", self._on_configure)
        self.canvas.bind("<Button-4>", self._on_wheel)
        self.canvas.bind("<Button-5>", self._on_wheel)

    # ------------------------------------------------------------ 界面状态
    def _canvas_size(self):
        return max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())

    def _refresh_title(self):
        name = os.path.basename(self.path) if self.path else "未命名"
        mark = " *" if self.dirty else ""
        self.title("%s%s - PGM 修改器" % (name, mark))

    def _set_dirty(self, dirty=True):
        self.dirty = dirty
        self._refresh_title()

    def _update_tool_state(self):
        self.canvas.configure(cursor=CURSORS.get(self.tool.get(), "arrow"))
        self.tool_hint.configure(text=TOOL_HINTS.get(self.tool.get(), ""))

    def _update_history_menu(self):
        self.edit_menu.entryconfigure(
            0, state="normal" if self.undo_stack else "disabled")
        self.edit_menu.entryconfigure(
            1, state="normal" if self.redo_stack else "disabled")

    def _update_info(self):
        if self.image is None:
            for label in self.info_labels.values():
                label.configure(text="—")
            return
        name = os.path.basename(self.path) if self.path else "未保存"
        self.info_labels["文件"].configure(text=name)
        self.info_labels["尺寸"].configure(text="%d × %d" % self.image.size)
        self.info_labels["最大值"].configure(text=str(self.image.maxval))
        self.info_labels["格式"].configure(
            text="P2 (ASCII)" if self.image.magic == "P2" else "P5 (二进制)")

    def _update_zoom_label(self):
        self.zoom_label.configure(text="%d%%" % round(self.zoom * 100))

    def _update_status(self, cx=None, cy=None):
        parts = []
        if self.image is not None and cx is not None and cy is not None:
            point = self._canvas_to_image(cx, cy)
            if point is None:
                parts.append("坐标 —")
            else:
                ix, iy = point
                value = self.image.pixels[iy * self.image.width + ix]
                parts.append("坐标 (%d, %d)   值 = %d" % (ix, iy, value))
        elif self.image is not None:
            total = self.image.width * self.image.height
            parts.append("图像 %d × %d   最大值 %d   %s   共 %s 像素"
                         % (self.image.width, self.image.height, self.image.maxval,
                            self.image.magic, format(total, ",")))
        if self.image is not None:
            parts.append("缩放 %d%%" % round(self.zoom * 100))
        if not parts:
            parts.append("就绪")
        text = "   |   ".join(parts)
        if self._status_job is None:
            self.status.configure(text=text)

    def _notify(self, text, timeout=3500):
        if self._status_job is not None:
            self.after_cancel(self._status_job)
        self.status.configure(text=text)
        self._status_job = self.after(timeout, self._restore_status)

    def _restore_status(self):
        self._status_job = None
        self._update_status()

    # ------------------------------------------------------------ 渲染
    def _schedule_render(self):
        if self._render_job is None:
            self._render_job = self.after(15, self._render_now)

    def _render_now(self):
        self._render_job = None
        self.render()

    def _clamp_view(self):
        if self.image is None:
            return
        cw, ch = self._canvas_size()
        tw = int(math.ceil(self.image.width * self.zoom))
        th = int(math.ceil(self.image.height * self.zoom))
        self.view_x = max(0, min(int(self.view_x), max(0, tw - cw)))
        self.view_y = max(0, min(int(self.view_y), max(0, th - ch)))

    def _rebuild_display(self):
        self._display = None if self.image is None else self.image.to_8bit_bytearray()

    def render(self):
        self._render_job = None
        cw, ch = self._canvas_size()
        if self.image is None:
            self.canvas.delete("all")
            self._canvas_item = None
            self.photo = None
            self._view = {"vx": 0, "vy": 0, "offx": 0, "offy": 0,
                          "zoom": 1.0, "dw": 0, "dh": 0}
            self.canvas.create_text(
                cw // 2, ch // 2, fill="#9a9a9a",
                text="使用「文件 → 打开」载入 .pgm 图像",
                font=("TkDefaultFont", 14))
            self._update_scrollbars()
            self._update_zoom_label()
            self._update_status()
            return

        image = self.image
        W, H = image.width, image.height
        zoom = self.zoom
        tw = W * zoom
        th = H * zoom

        if tw <= cw:
            offx, vx = int(round((cw - tw) / 2)), 0
            dw = max(1, min(cw, int(math.ceil(tw))))
        else:
            offx, vx = 0, int(self.view_x)
            dw = max(1, min(cw, int(math.ceil(tw - vx))))
        if th <= ch:
            offy, vy = int(round((ch - th) / 2)), 0
            dh = max(1, min(ch, int(math.ceil(th))))
        else:
            offy, vy = 0, int(self.view_y)
            dh = max(1, min(ch, int(math.ceil(th - vy))))

        inv = 1.0 / zoom
        xmap = [min(W - 1, int(math.floor((vx + j) * inv))) for j in range(dw)]
        ymap = [min(H - 1, int(math.floor((vy + i) * inv))) for i in range(dh)]
        display = self._display
        data = bytearray()
        for iy in ymap:
            base = iy * W
            data.extend(display[base + ix] for ix in xmap)

        header = b"P5\n%d %d\n255\n" % (dw, dh)
        self.photo = tk.PhotoImage(data=header + bytes(data), master=self)
        if self._canvas_item is None:
            self._canvas_item = self.canvas.create_image(
                offx, offy, anchor="nw", image=self.photo)
        else:
            self.canvas.itemconfigure(self._canvas_item, image=self.photo)
            self.canvas.coords(self._canvas_item, offx, offy)
        self.canvas.tag_lower(self._canvas_item)

        self._view = {"vx": vx, "vy": vy, "offx": offx, "offy": offy,
                      "zoom": zoom, "dw": dw, "dh": dh}
        self._update_scrollbars()
        self._update_zoom_label()
        self._update_status()

    def _update_scrollbars(self):
        if self.image is None:
            for bar in (self.hbar, self.vbar):
                bar.state(["disabled"])
                bar.set(0, 1)
            return
        cw, ch = self._canvas_size()
        tw = self.image.width * self.zoom
        th = self.image.height * self.zoom
        if tw > cw:
            self.hbar.state(["!disabled"])
            first = self.view_x / tw
            last = min(1.0, (self.view_x + cw) / tw)
            self.hbar.set(first, last)
        else:
            self.hbar.state(["disabled"])
            self.hbar.set(0, 1)
        if th > ch:
            self.vbar.state(["!disabled"])
            first = self.view_y / th
            last = min(1.0, (self.view_y + ch) / th)
            self.vbar.set(first, last)
        else:
            self.vbar.state(["disabled"])
            self.vbar.set(0, 1)

    def _on_configure(self, event):
        self._clamp_view()
        self._schedule_render()

    def _on_hscroll(self, *args):
        if self.image is None or not args:
            return
        cw, _ = self._canvas_size()
        tw = self.image.width * self.zoom
        if tw <= cw:
            return
        if args[0] == "moveto":
            self.view_x = int(float(args[1]) * tw)
        elif args[0] == "scroll":
            amount = int(args[1])
            unit = args[2] if len(args) > 2 else "units"
            step = 60 if unit == "units" else cw
            self.view_x += amount * step
        self._clamp_view()
        self._schedule_render()

    def _on_vscroll(self, *args):
        if self.image is None or not args:
            return
        _, ch = self._canvas_size()
        th = self.image.height * self.zoom
        if th <= ch:
            return
        if args[0] == "moveto":
            self.view_y = int(float(args[1]) * th)
        elif args[0] == "scroll":
            amount = int(args[1])
            unit = args[2] if len(args) > 2 else "units"
            step = 60 if unit == "units" else ch
            self.view_y += amount * step
        self._clamp_view()
        self._schedule_render()

    def _on_wheel(self, event):
        if self.image is None:
            return
        if event.state & 0x4:  # Ctrl：缩放
            self._zoom_step(1 if event.num == 4 else -1,
                            anchor=(event.x, event.y))
            return
        step = -60 if event.num == 4 else 60
        if event.state & 0x1:  # Shift：水平滚动
            self.view_x += step
        else:
            self.view_y += step
        self._clamp_view()
        self._schedule_render()

    # ------------------------------------------------------------ 缩放/视图
    def _zoom_step(self, direction, anchor=None):
        if self.image is None:
            return
        current = self.zoom
        if direction > 0:
            candidates = [z for z in ZOOM_LEVELS if z > current * 1.001]
            target = candidates[0] if candidates else ZOOM_LEVELS[-1]
        else:
            candidates = [z for z in ZOOM_LEVELS if z < current / 1.001]
            target = candidates[-1] if candidates else ZOOM_LEVELS[0]
        self._set_zoom(target, anchor)

    def _set_zoom(self, zoom, anchor=None):
        if self.image is None:
            return
        zoom = max(ZOOM_LEVELS[0], min(ZOOM_LEVELS[-1], zoom))
        cw, ch = self._canvas_size()
        ax, ay = (cw / 2.0, ch / 2.0) if anchor is None else (float(anchor[0]), float(anchor[1]))
        view = self._view
        old = view["zoom"]
        if old <= 0:
            old = 1.0
        image_x = (ax - view["offx"] + view["vx"]) / old
        image_y = (ay - view["offy"] + view["vy"]) / old
        self.zoom = zoom
        tw = self.image.width * zoom
        th = self.image.height * zoom
        self.view_x = 0 if tw <= cw else int(image_x * zoom - ax)
        self.view_y = 0 if th <= ch else int(image_y * zoom - ay)
        self._clamp_view()
        self.render()

    def actual_size(self):
        if self.image is None:
            return
        self.zoom = 1.0
        self.view_x = self.view_y = 0
        self.render()

    def fit_to_window(self, _attempt=0):
        if self.image is None:
            return
        cw, ch = self._canvas_size()
        if (cw < 20 or ch < 20) and _attempt < 10:
            # 窗口尚未完成布局，稍后再试
            self.after(50, lambda: self.fit_to_window(_attempt + 1))
            return
        zoom = min((cw - 12) / self.image.width,
                   (ch - 12) / self.image.height)
        zoom = max(ZOOM_LEVELS[0], min(ZOOM_LEVELS[-1], zoom))
        self.zoom = zoom
        self.view_x = self.view_y = 0
        self.render()

    # ------------------------------------------------------------ 文件操作
    def _confirm_discard(self):
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel(
            "未保存的修改", "当前图像有未保存的修改，要先保存吗？", parent=self)
        if answer is None:
            return False
        if answer:
            return self.save_image()
        return True

    def open_image(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            parent=self, title="打开 PGM 图像",
            filetypes=[("PGM 图像", "*.pgm"), ("所有文件", "*")])
        if not path:
            return
        try:
            image = load_pgm(path)
        except Exception as exc:
            messagebox.showerror("打开失败", "%s\n\n%s" % (path, exc), parent=self)
            return
        self._set_image(image, path)

    def _set_image(self, image, path=None, fit=True):
        self.image = image
        self.path = path
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.dirty = False
        self._stroke_snapshot = None
        self._stroke_changed = False
        self._last_px = None
        self._rebuild_display()
        self.brush_scale.configure(to=image.maxval)
        if self.brush_value.get() > image.maxval:
            self.brush_value.set(image.maxval)
        self._update_history_menu()
        self._update_info()
        self._refresh_title()
        if fit:
            self.update_idletasks()
            self.fit_to_window()
        else:
            self.render()

    def save_image(self):
        if self.image is None:
            return False
        if self.path is None:
            return self.save_image_as()
        try:
            self.image.save(self.path, self.image.magic)
        except OSError as exc:
            messagebox.showerror("保存失败", str(exc), parent=self)
            return False
        self._set_dirty(False)
        self._notify("已保存到 %s" % self.path)
        return True

    def save_image_as(self):
        if self.image is None:
            return False
        initial = os.path.basename(self.path) if self.path else "untitled.pgm"
        path = filedialog.asksaveasfilename(
            parent=self, title="另存为", defaultextension=".pgm",
            initialfile=initial, filetypes=[("PGM 图像", "*.pgm")])
        if not path:
            return False
        magic = self._ask_save_format(default=self.image.magic)
        if magic is None:
            return False
        try:
            self.image.save(path, magic)
        except OSError as exc:
            messagebox.showerror("保存失败", str(exc), parent=self)
            return False
        self.path = path
        self.image.magic = magic
        self._set_dirty(False)
        self._update_info()
        self._notify("已保存到 %s（%s）" % (path, magic))
        return True

    def _ask_save_format(self, default="P5"):
        dialog = tk.Toplevel(self)
        dialog.title("保存格式")
        dialog.transient(self)
        dialog.resizable(False, False)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="选择 PGM 存储格式：").pack(anchor="w", pady=(0, 6))
        variable = tk.StringVar(value=default)
        ttk.Radiobutton(frame, text="P5 — 二进制（文件更小）", value="P5",
                        variable=variable).pack(anchor="w")
        ttk.Radiobutton(frame, text="P2 — ASCII 文本（可读）", value="P2",
                        variable=variable).pack(anchor="w")
        result = {"value": None}

        def confirm():
            result["value"] = variable.get()
            dialog.destroy()

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="取消", command=dialog.destroy).pack(side="right")
        ttk.Button(buttons, text="确定", command=confirm).pack(side="right", padx=(0, 6))
        dialog.bind("<Return>", lambda e: confirm())
        dialog.bind("<Escape>", lambda e: dialog.destroy())
        _center_on_parent(dialog, self)
        self.wait_window(dialog)
        return result["value"]

    def export_png(self):
        if self.image is None:
            return
        initial = (os.path.splitext(os.path.basename(self.path))[0]
                   if self.path else "untitled") + ".png"
        path = filedialog.asksaveasfilename(
            parent=self, title="导出 PNG", defaultextension=".png",
            initialfile=initial, filetypes=[("PNG 图像", "*.png")])
        if not path:
            return
        try:
            write_png(path, self.image)
        except OSError as exc:
            messagebox.showerror("导出失败", str(exc), parent=self)
            return
        self._notify("已导出 PNG：%s" % path)

    def open_batch_dialog(self):
        initial = [self.path] if self.path else []
        dialog = BatchDialog(self, initial)
        _center_on_parent(dialog, self)
        self.wait_window(dialog)

    def show_help(self):
        messagebox.showinfo(
            "使用说明",
            "1. 「文件 → 打开」载入 .pgm（P2/P5，支持 8/16 位）。\n"
            "2. 左侧选择工具：画笔可逐像素改值，取色可拾取灰度，裁剪可框选，"
            "平移可拖动画面。\n"
            "3. 「图像 → 调整」可实时预览亮度、对比度、伽马、反色与二值化。\n"
            "4. 鼠标滚轮上下滚动，Shift+滚轮水平滚动，Ctrl+滚轮缩放，"
            "中键/右键拖动平移。\n"
            "5. 撤销 Ctrl+Z，重做 Ctrl+Y。\n"
            "6. 「文件 → 批量处理」可对多张图应用同样的调整并转换 P2/P5/PNG。\n"
            "7. 保存时可在 P2（ASCII）与 P5（二进制）之间选择。",
            parent=self)

    def show_about(self):
        messagebox.showinfo(
            "关于", "PGM 修改器\n\n纯 Python + Tkinter 的 Netpbm PGM 灰度图像编辑器。",
            parent=self)

    def close_app(self):
        if not self._confirm_discard():
            return
        self.destroy()

    # ------------------------------------------------------------ 历史记录
    def _push_undo(self, label, snapshot=None):
        if self.image is None:
            return
        image = snapshot if snapshot is not None else self.image.copy()
        self.undo_stack.append((image, label))
        if len(self.undo_stack) > 30:
            del self.undo_stack[0]
        self.redo_stack.clear()
        self._set_dirty(True)
        self._update_history_menu()

    def _apply_operation(self, function, label, reset_view=False):
        if self.image is None:
            return
        try:
            new_image = function(self.image)
        except Exception as exc:  # 参数或运算错误
            messagebox.showerror("操作失败", str(exc), parent=self)
            return
        self._push_undo(label)
        self.image = new_image
        self._rebuild_display()
        self.brush_scale.configure(to=self.image.maxval)
        if self.brush_value.get() > self.image.maxval:
            self.brush_value.set(self.image.maxval)
        self._update_info()
        self._refresh_title()
        if reset_view:
            self.fit_to_window()
        else:
            self._clamp_view()
            self.render()
        self._notify("已应用：%s" % label)

    def undo(self):
        if not self.undo_stack:
            return
        image, label = self.undo_stack.pop()
        self.redo_stack.append((self.image.copy(), label))
        self.image = image
        self._after_history_change("撤销：" + label)

    def redo(self):
        if not self.redo_stack:
            return
        image, label = self.redo_stack.pop()
        self.undo_stack.append((self.image.copy(), label))
        self.image = image
        self._after_history_change("重做：" + label)

    def _after_history_change(self, message):
        self._rebuild_display()
        self.brush_scale.configure(to=self.image.maxval)
        if self.brush_value.get() > self.image.maxval:
            self.brush_value.set(self.image.maxval)
        self._update_info()
        self._set_dirty(True)
        self._update_history_menu()
        self._clamp_view()
        self.render()
        self._notify(message)

    # ------------------------------------------------------------ 像素编辑
    def _canvas_to_image(self, cx, cy, clamp=False):
        if self.image is None or self._view["dw"] == 0:
            return None
        view = self._view
        zoom = view["zoom"]
        dx = cx - view["offx"] + view["vx"]
        dy = cy - view["offy"] + view["vy"]
        ix = int(math.floor(dx / zoom))
        iy = int(math.floor(dy / zoom))
        W, H = self.image.size
        if clamp:
            return max(0, min(W - 1, ix)), max(0, min(H - 1, iy))
        if 0 <= ix < W and 0 <= iy < H:
            return ix, iy
        return None

    def _photo_rect(self, ix, iy):
        """像素在显示用 PhotoImage 中对应的矩形（x0,y0,x1,y1）。"""
        view = self._view
        if self.photo is None:
            return None
        zoom = view["zoom"]
        x0 = int(math.floor(ix * zoom - view["vx"]))
        x1 = int(math.ceil((ix + 1) * zoom - view["vx"]))
        y0 = int(math.floor(iy * zoom - view["vy"]))
        y1 = int(math.ceil((iy + 1) * zoom - view["vy"]))
        x0 = max(0, min(view["dw"], x0))
        x1 = max(0, min(view["dw"], x1))
        y0 = max(0, min(view["dh"], y0))
        y1 = max(0, min(view["dh"], y1))
        if x1 <= x0:
            x1 = min(view["dw"], x0 + 1)
        if y1 <= y0:
            y1 = min(view["dh"], y0 + 1)
        if x0 >= x1 or y0 >= y1:
            return None
        return x0, y0, x1, y1

    def _paint_pixel(self, ix, iy):
        image = self.image
        value = int(self._stroke_value)
        value = max(0, min(image.maxval, value))
        index = iy * image.width + ix
        if image.pixels[index] == value:
            return False
        image.pixels[index] = value
        gray = value if image.maxval == 255 else int(value * 255.0 / image.maxval + 0.5)
        gray = max(0, min(255, gray))
        self._display[index] = gray
        rect = self._photo_rect(ix, iy)
        if rect is not None:
            color = "#%02x%02x%02x" % (gray, gray, gray)
            self.photo.put(color, to=rect)
        return True

    def _paint_segment(self, start, end):
        x0, y0 = start
        x1, y1 = end
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            if self._paint_pixel(x0, y0):
                self._stroke_changed = True
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def _on_left_press(self, event):
        self.canvas.focus_set()
        if self.image is None:
            return
        tool = self.tool.get()
        if tool == "pan":
            self._pan_start = (event.x, event.y, self.view_x, self.view_y)
            return
        if tool == "crop":
            point = self._canvas_to_image(event.x, event.y, clamp=True)
            if point is None:
                return
            self._crop_start = (event.x, event.y)
            self.canvas.delete("croprect")
            self.canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                         outline="#ff5555", width=2, dash=(5, 3),
                                         tags="croprect")
            return
        point = self._canvas_to_image(event.x, event.y)
        if point is None:
            return
        if tool == "pick":
            value = self.image.pixels[point[1] * self.image.width + point[0]]
            self.brush_value.set(value)
            self._notify("已取色：%d" % value)
            return
        self._stroke_snapshot = self.image.copy()
        self._stroke_label = "画笔" if tool == "brush" else "橡皮"
        self._stroke_value = (self.image.maxval if tool == "eraser"
                              else self.brush_value.get())
        self._stroke_changed = False
        self._last_px = point
        self._paint_segment(point, point)
        self._update_status(event.x, event.y)

    def _on_canvas_motion(self, event):
        if self._pan_start is not None:
            start_x, start_y, original_x, original_y = self._pan_start
            self.view_x = original_x - (event.x - start_x)
            self.view_y = original_y - (event.y - start_y)
            self._clamp_view()
            self._schedule_render()
            return
        if self._crop_start is not None:
            self.canvas.coords("croprect", self._crop_start[0], self._crop_start[1],
                               event.x, event.y)
            return
        if self._stroke_snapshot is not None and self._last_px is not None:
            point = self._canvas_to_image(event.x, event.y, clamp=True)
            if point is not None:
                self._paint_segment(self._last_px, point)
                self._last_px = point
        self._update_status(event.x, event.y)

    def _on_motion(self, event):
        self._update_status(event.x, event.y)

    def _on_left_release(self, event):
        if self._stroke_snapshot is not None:
            snapshot = self._stroke_snapshot
            label = self._stroke_label
            changed = self._stroke_changed
            self._stroke_snapshot = None
            self._stroke_label = None
            self._last_px = None
            self._stroke_changed = False
            if changed:
                self._push_undo(label, snapshot=snapshot)
            else:
                self._notify("没有像素发生变化")
            self._update_status(event.x, event.y)
            return
        if self._pan_start is not None:
            self._pan_start = None
            return
        if self._crop_start is not None:
            start = self._crop_start
            self._crop_start = None
            self.canvas.delete("croprect")
            first = self._canvas_to_image(start[0], start[1], clamp=True)
            second = self._canvas_to_image(event.x, event.y, clamp=True)
            if first is None or second is None:
                return
            left, right = sorted((first[0], second[0]))
            top, bottom = sorted((first[1], second[1]))
            width = right - left + 1
            height = bottom - top + 1
            if messagebox.askyesno(
                    "裁剪", "裁剪为 %d × %d 像素？" % (width, height), parent=self):
                self._apply_operation(
                    lambda img: ops.crop(img, left, top, width, height),
                    "裁剪", reset_view=True)

    def _on_pan_start(self, event):
        if self.image is None:
            return
        self._pan_start = (event.x, event.y, self.view_x, self.view_y)

    def _on_pan_end(self, event):
        self._pan_start = None

    def _cancel_crop(self, event=None):
        self._crop_start = None
        self.canvas.delete("croprect")

    # ------------------------------------------------------------ 图像命令
    def open_adjust_dialog(self):
        if self.image is None:
            messagebox.showinfo("提示", "请先打开一张 PGM 图像。", parent=self)
            return
        dialog = AdjustDialog(self)
        _center_on_parent(dialog, self)
        self.wait_window(dialog)

    def open_resize_dialog(self):
        if self.image is None:
            messagebox.showinfo("提示", "请先打开一张 PGM 图像。", parent=self)
            return
        dialog = ResizeDialog(self)
        _center_on_parent(dialog, self)
        self.wait_window(dialog)
        if dialog.result:
            width, height, method = dialog.result
            self._apply_operation(
                lambda img: ops.resize(img, width, height, method), "缩放")

    def normalize_image(self):
        self._apply_operation(ops.normalize, "自动拉伸")

    def _rotate(self, degrees):
        if degrees == 90:
            self._apply_operation(ops.rotate_90_cw, "顺时针旋转 90°", reset_view=True)
        elif degrees == -90:
            self._apply_operation(ops.rotate_90_ccw, "逆时针旋转 90°", reset_view=True)
        else:
            self._apply_operation(ops.rotate_180, "旋转 180°")

    def _flip_h(self):
        self._apply_operation(ops.flip_horizontal, "水平翻转")

    def _flip_v(self):
        self._apply_operation(ops.flip_vertical, "垂直翻转")


# ===================================================================== 调整对话框
class AdjustDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.maxval = app.image.maxval
        self.preview_source = _make_preview(app.image, 360)
        self._preview_job = None
        self._preview_photo = None

        self.title("调整图像")
        self.transient(app)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self.brightness = tk.IntVar(value=0)
        self.contrast = tk.IntVar(value=100)
        self.gamma = tk.DoubleVar(value=1.0)
        self.invert = tk.BooleanVar(value=False)
        self.threshold_on = tk.BooleanVar(value=False)
        self.threshold_pct = tk.IntVar(value=50)

        self._build()
        self.after_idle(self.grab_set)
        self._update_preview()

    def _build(self):
        outer = ttk.Frame(self, padding=10)
        outer.pack(fill="both", expand=True)

        self.preview_label = tk.Label(outer, bg=CANVAS_BG, bd=1, relief="sunken")
        self.preview_label.pack(pady=(0, 8))

        controls = ttk.Frame(outer)
        controls.pack(fill="x")

        def add_scale(row, text, variable, from_, to, resolution=1):
            ttk.Label(controls, text=text).grid(row=row, column=0, sticky="w",
                                                pady=(4, 0))
            scale = tk.Scale(controls, from_=from_, to=to, orient="horizontal",
                             variable=variable, resolution=resolution,
                             showvalue=True, length=260,
                             highlightthickness=0,
                             command=lambda value: self._schedule_preview())
            scale.grid(row=row, column=1, sticky="ew", pady=(4, 0))
            return scale

        add_scale(0, "亮度 (%)", self.brightness, -100, 100)
        add_scale(1, "对比度 (%)", self.contrast, 10, 300)
        add_scale(2, "伽马", self.gamma, 0.1, 5.0, 0.05)

        ttk.Checkbutton(controls, text="反色", variable=self.invert,
                        command=self._schedule_preview).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        threshold_row = ttk.Frame(controls)
        threshold_row.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Checkbutton(threshold_row, text="二值化，阈值 (%)",
                        variable=self.threshold_on,
                        command=self._on_threshold_toggle).pack(side="left")
        self.threshold_scale = tk.Scale(
            threshold_row, from_=0, to=100, orient="horizontal",
            variable=self.threshold_pct, resolution=1, showvalue=True, length=180,
            highlightthickness=0, command=lambda value: self._schedule_preview())
        self.threshold_scale.pack(side="left", fill="x", expand=True)
        self.threshold_scale.configure(state="disabled")

        controls.columnconfigure(1, weight=1)

        buttons = ttk.Frame(outer)
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="取消", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="应用", command=self._apply).pack(
            side="right", padx=(0, 6))
        ttk.Button(buttons, text="重置", command=self._reset).pack(side="left")

    def _on_threshold_toggle(self):
        self.threshold_scale.configure(
            state="normal" if self.threshold_on.get() else "disabled")
        self._schedule_preview()

    def _current_options(self):
        return BatchOptions(
            brightness_pct=float(self.brightness.get()),
            contrast=self.contrast.get() / 100.0,
            gamma=max(0.05, float(self.gamma.get())),
            invert=self.invert.get(),
            threshold_pct=(float(self.threshold_pct.get())
                           if self.threshold_on.get() else None),
        )

    def _schedule_preview(self):
        if self._preview_job is not None:
            self.after_cancel(self._preview_job)
        self._preview_job = self.after(30, self._update_preview)

    def _update_preview(self):
        self._preview_job = None
        image = apply_pipeline(self.preview_source, self._current_options())
        self._preview_photo = tk.PhotoImage(
            data=_pgm_display_data(image), master=self)
        self.preview_label.configure(image=self._preview_photo)

    def _reset(self):
        self.brightness.set(0)
        self.contrast.set(100)
        self.gamma.set(1.0)
        self.invert.set(False)
        self.threshold_on.set(False)
        self.threshold_pct.set(50)
        self.threshold_scale.configure(state="disabled")
        self._update_preview()

    def _apply(self):
        options = self._current_options()
        self.destroy()
        self.app._apply_operation(
            lambda img: apply_pipeline(img, options), "调整图像")

    def destroy(self):
        if self._preview_job is not None:
            try:
                self.after_cancel(self._preview_job)
            except tk.TclError:
                pass
            self._preview_job = None
        super().destroy()


# ===================================================================== 缩放对话框
class ResizeDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.result = None
        self.original = app.image.size

        self.title("缩放图像")
        self.transient(app)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        width, height = self.original
        self.width_var = tk.StringVar(value=str(width))
        self.height_var = tk.StringVar(value=str(height))
        self.keep_ratio = tk.BooleanVar(value=True)
        self.method = tk.StringVar(value="最近邻")
        self._syncing = False

        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="原始尺寸：%d × %d" % (width, height)).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        ttk.Label(frame, text="宽度").grid(row=1, column=0, sticky="w", pady=3)
        self.width_entry = ttk.Entry(frame, textvariable=self.width_var, width=12)
        self.width_entry.grid(row=1, column=1, sticky="w", pady=3)
        ttk.Label(frame, text="高度").grid(row=2, column=0, sticky="w", pady=3)
        self.height_entry = ttk.Entry(frame, textvariable=self.height_var, width=12)
        self.height_entry.grid(row=2, column=1, sticky="w", pady=3)
        ttk.Checkbutton(frame, text="保持宽高比", variable=self.keep_ratio).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(frame, text="方法").grid(row=4, column=0, sticky="w", pady=(8, 0))
        ttk.Combobox(frame, textvariable=self.method, state="readonly",
                     values=("最近邻", "双线性"), width=10).grid(
            row=4, column=1, sticky="w", pady=(8, 0))

        buttons = ttk.Frame(frame)
        buttons.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(buttons, text="取消", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="确定", command=self._confirm).pack(
            side="right", padx=(0, 6))

        self.width_entry.bind("<KeyRelease>", self._on_width_change)
        self.height_entry.bind("<KeyRelease>", self._on_height_change)
        self.bind("<Return>", lambda e: self._confirm())
        self.bind("<Escape>", lambda e: self.destroy())
        self.after_idle(self.grab_set)

    def _on_width_change(self, event=None):
        if not self.keep_ratio.get() or self._syncing:
            return
        try:
            width = int(self.width_var.get())
        except ValueError:
            return
        self._syncing = True
        self.height_var.set(str(max(1, round(width * self.original[1] / self.original[0]))))
        self._syncing = False

    def _on_height_change(self, event=None):
        if not self.keep_ratio.get() or self._syncing:
            return
        try:
            height = int(self.height_var.get())
        except ValueError:
            return
        self._syncing = True
        self.width_var.set(str(max(1, round(height * self.original[0] / self.original[1]))))
        self._syncing = False

    def _confirm(self):
        try:
            width = int(self.width_var.get())
            height = int(self.height_var.get())
        except ValueError:
            messagebox.showerror("参数错误", "宽度和高度必须是整数。", parent=self)
            return
        if width <= 0 or height <= 0:
            messagebox.showerror("参数错误", "宽度和高度必须大于 0。", parent=self)
            return
        if width * height > 100_000_000:
            messagebox.showerror("参数错误", "目标尺寸过大。", parent=self)
            return
        method = "bilinear" if self.method.get() == "双线性" else "nearest"
        self.result = (width, height, method)
        self.destroy()


# ===================================================================== 批量对话框
class BatchDialog(tk.Toplevel):
    def __init__(self, app, initial_files=None):
        super().__init__(app)
        self.app = app
        self.files = list(initial_files or [])
        self.format_map = {
            FORMAT_KEEP: "保持原格式",
            FORMAT_P2: "P2 (ASCII)",
            FORMAT_P5: "P5 (二进制)",
            FORMAT_PNG: "PNG",
        }
        self.format_reverse = {v: k for k, v in self.format_map.items()}

        self.title("批量处理")
        self.transient(app)
        self.geometry("760x760")
        self.minsize(680, 640)
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self._build()
        self._refresh_file_list()
        self.after_idle(self.grab_set)

    def _build(self):
        outer = ttk.Frame(self, padding=10)
        outer.pack(fill="both", expand=True)

        files_frame = ttk.LabelFrame(outer, text="输入文件", padding=8)
        files_frame.pack(fill="both", expand=True)

        list_wrap = ttk.Frame(files_frame)
        list_wrap.pack(side="left", fill="both", expand=True)
        self.file_list = tk.Listbox(list_wrap, height=7, selectmode="extended")
        self.file_list.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(list_wrap, orient="vertical",
                               command=self.file_list.yview)
        scroll.pack(side="right", fill="y")
        self.file_list.configure(yscrollcommand=scroll.set)

        buttons = ttk.Frame(files_frame)
        buttons.pack(side="right", fill="y", padx=(8, 0))
        ttk.Button(buttons, text="添加文件…", command=self.add_files).pack(fill="x")
        ttk.Button(buttons, text="添加文件夹…", command=self.add_folder).pack(
            fill="x", pady=(4, 0))
        ttk.Button(buttons, text="移除所选", command=self.remove_selected).pack(
            fill="x", pady=(4, 0))
        ttk.Button(buttons, text="清空", command=self.clear_files).pack(
            fill="x", pady=(4, 0))

        options = ttk.LabelFrame(outer, text="处理选项", padding=8)
        options.pack(fill="x", pady=(8, 0))

        ttk.Label(options, text="亮度 (%)").grid(row=0, column=0, sticky="w", pady=2)
        self.e_brightness = ttk.Entry(options, width=10)
        self.e_brightness.insert(0, "0")
        self.e_brightness.grid(row=0, column=1, sticky="w", padx=(4, 14), pady=2)

        ttk.Label(options, text="对比度 (%)").grid(row=0, column=2, sticky="w", pady=2)
        self.e_contrast = ttk.Entry(options, width=10)
        self.e_contrast.insert(0, "100")
        self.e_contrast.grid(row=0, column=3, sticky="w", padx=(4, 14), pady=2)

        ttk.Label(options, text="伽马").grid(row=0, column=4, sticky="w", pady=2)
        self.e_gamma = ttk.Entry(options, width=10)
        self.e_gamma.insert(0, "1.0")
        self.e_gamma.grid(row=0, column=5, sticky="w", padx=(4, 0), pady=2)

        self.chk_invert = tk.BooleanVar(value=False)
        ttk.Checkbutton(options, text="反色", variable=self.chk_invert).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

        self.chk_threshold = tk.BooleanVar(value=False)
        ttk.Checkbutton(options, text="二值化，阈值 (%)",
                        variable=self.chk_threshold,
                        command=self._toggle_threshold).grid(
            row=1, column=2, columnspan=2, sticky="w", pady=(6, 0))
        self.e_threshold = ttk.Entry(options, width=10)
        self.e_threshold.insert(0, "50")
        self.e_threshold.configure(state="disabled")
        self.e_threshold.grid(row=1, column=4, sticky="w", padx=(4, 0), pady=(6, 0))

        ttk.Label(options, text="缩放到").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.e_width = ttk.Entry(options, width=8)
        self.e_width.insert(0, "0")
        self.e_width.grid(row=2, column=1, sticky="w", padx=(4, 0), pady=(6, 0))
        ttk.Label(options, text="×").grid(row=2, column=2, sticky="w", pady=(6, 0))
        self.e_height = ttk.Entry(options, width=8)
        self.e_height.insert(0, "0")
        self.e_height.grid(row=2, column=3, sticky="w", padx=(4, 8), pady=(6, 0))
        self.resize_method = tk.StringVar(value="最近邻")
        ttk.Combobox(options, textvariable=self.resize_method, state="readonly",
                     values=("最近邻", "双线性"), width=8).grid(
            row=2, column=4, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(options, text="（宽高填 0 表示不缩放）",
                  foreground="#666").grid(row=3, column=0, columnspan=6,
                                          sticky="w", pady=(2, 0))

        output = ttk.LabelFrame(outer, text="输出", padding=8)
        output.pack(fill="x", pady=(8, 0))

        ttk.Label(output, text="格式").grid(row=0, column=0, sticky="w")
        self.format_var = tk.StringVar(value=self.format_map[FORMAT_KEEP])
        ttk.Combobox(output, textvariable=self.format_var, state="readonly",
                     values=list(self.format_map.values()), width=14).grid(
            row=0, column=1, sticky="w", padx=(4, 14))

        ttk.Label(output, text="输出目录").grid(row=0, column=2, sticky="w")
        self.e_outdir = ttk.Entry(output, width=36)
        self.e_outdir.insert(0, os.path.join(os.getcwd(), "pgm_out"))
        self.e_outdir.grid(row=0, column=3, sticky="ew", padx=(4, 4))
        ttk.Button(output, text="浏览…", command=self.choose_outdir).grid(
            row=0, column=4, sticky="w")
        output.columnconfigure(3, weight=1)

        run_row = ttk.Frame(outer)
        run_row.pack(fill="x", pady=(10, 0))
        self.progress = ttk.Progressbar(run_row, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_run = ttk.Button(run_row, text="开始处理", command=self.run)
        self.btn_run.pack(side="left")
        ttk.Button(run_row, text="关闭", command=self.destroy).pack(
            side="left", padx=(6, 0))

        log_frame = ttk.LabelFrame(outer, text="日志", padding=6)
        log_frame.pack(fill="both", expand=True, pady=(8, 0))
        self.log = tk.Text(log_frame, height=7, state="disabled", wrap="none")
        self.log.pack(side="left", fill="both", expand=True)
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical",
                                   command=self.log.yview)
        log_scroll.pack(side="right", fill="y")
        self.log.configure(yscrollcommand=log_scroll.set)

    def _toggle_threshold(self):
        self.e_threshold.configure(
            state="normal" if self.chk_threshold.get() else "disabled")

    def _refresh_file_list(self):
        self.file_list.delete(0, "end")
        for path in self.files:
            self.file_list.insert("end", path)

    def add_files(self):
        paths = filedialog.askopenfilenames(
            parent=self, title="选择 PGM 文件",
            filetypes=[("PGM 图像", "*.pgm"), ("所有文件", "*")])
        for path in paths:
            if path not in self.files:
                self.files.append(path)
        self._refresh_file_list()

    def add_folder(self):
        folder = filedialog.askdirectory(parent=self, title="选择包含 .pgm 的文件夹")
        if not folder:
            return
        added = 0
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith(".pgm"):
                path = os.path.join(folder, name)
                if path not in self.files:
                    self.files.append(path)
                    added += 1
        self._refresh_file_list()
        self._log("从 %s 添加了 %d 个文件" % (folder, added))

    def remove_selected(self):
        for index in reversed(self.file_list.curselection()):
            del self.files[index]
        self._refresh_file_list()

    def clear_files(self):
        self.files.clear()
        self._refresh_file_list()

    def choose_outdir(self):
        folder = filedialog.askdirectory(
            parent=self, title="选择输出目录",
            initialdir=self.e_outdir.get() or os.getcwd())
        if folder:
            self.e_outdir.delete(0, "end")
            self.e_outdir.insert(0, folder)

    def _log(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _parse_options(self):
        try:
            brightness = float(self.e_brightness.get().strip() or "0")
            contrast = float(self.e_contrast.get().strip() or "100")
            gamma = float(self.e_gamma.get().strip() or "1.0")
        except ValueError:
            messagebox.showerror("参数错误", "亮度/对比度/伽马必须是数字。", parent=self)
            return None
        if contrast <= 0:
            messagebox.showerror("参数错误", "对比度必须大于 0。", parent=self)
            return None
        if gamma <= 0:
            messagebox.showerror("参数错误", "伽马必须大于 0。", parent=self)
            return None
        threshold_pct = None
        if self.chk_threshold.get():
            try:
                threshold_pct = float(self.e_threshold.get().strip() or "50")
            except ValueError:
                messagebox.showerror("参数错误", "阈值百分比必须是数字。", parent=self)
                return None
            if not 0 <= threshold_pct <= 100:
                messagebox.showerror("参数错误", "阈值百分比需在 0..100 之间。",
                                     parent=self)
                return None
        try:
            width = int(self.e_width.get().strip() or "0")
            height = int(self.e_height.get().strip() or "0")
        except ValueError:
            messagebox.showerror("参数错误", "缩放宽高必须是整数。", parent=self)
            return None
        if width < 0 or height < 0 or (width > 0) != (height > 0):
            messagebox.showerror(
                "参数错误", "缩放时宽度和高度都要填正数；不缩放则都填 0。",
                parent=self)
            return None
        resize = (width, height) if width > 0 else None
        method = "bilinear" if self.resize_method.get() == "双线性" else "nearest"
        fmt = self.format_reverse[self.format_var.get()]
        return BatchOptions(
            brightness_pct=brightness,
            contrast=contrast / 100.0,
            gamma=gamma,
            invert=self.chk_invert.get(),
            threshold_pct=threshold_pct,
            resize=resize,
            resize_method=method,
            out_format=fmt,
        )

    def run(self):
        if not self.files:
            messagebox.showwarning("没有文件", "请先添加要处理的文件。", parent=self)
            return
        options = self._parse_options()
        if options is None:
            return
        out_dir = self.e_outdir.get().strip() or os.path.join(os.getcwd(), "pgm_out")
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("输出目录错误", str(exc), parent=self)
            return

        self.btn_run.state(["disabled"])
        self.progress.configure(maximum=len(self.files), value=0)
        self._log("开始处理 %d 个文件 → %s" % (len(self.files), out_dir))

        def report(done, total, result):
            source, target, error = result
            if error:
                self._log("失败 %s：%s" % (os.path.basename(source), error))
            else:
                self._log("完成 %s → %s" % (os.path.basename(source), target))
            self.progress.configure(value=done)
            self.update_idletasks()

        results = run_batch(self.files, options, out_dir, progress=report)
        ok = sum(1 for item in results if item[1] is not None)
        failed = len(results) - ok
        self._log("处理结束：成功 %d，失败 %d" % (ok, failed))
        self.btn_run.state(["!disabled"])
        messagebox.showinfo(
            "批量处理完成", "成功 %d 个，失败 %d 个。\n输出目录：%s" % (ok, failed, out_dir),
            parent=self)


# ===================================================================== 辅助
def _center_on_parent(window, parent):
    window.update_idletasks()
    width = window.winfo_reqwidth()
    height = window.winfo_reqheight()
    x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
    y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 2)
    window.geometry("+%d+%d" % (x, y))


def run():
    app = PGMEditorApp()
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        try:
            app._set_image(load_pgm(sys.argv[1]), sys.argv[1], fit=False)
            app.after(200, app.fit_to_window)
        except Exception as exc:
            messagebox.showerror("打开失败", str(exc), parent=app)
    app.mainloop()
