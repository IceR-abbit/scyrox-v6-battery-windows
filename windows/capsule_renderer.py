"""Native Windows GDI+ renderer for the tray icon and floating battery capsule."""

from __future__ import annotations

import ctypes
import math
from ctypes import wintypes

from battery_ui import BatterySnapshot, capsule_palette, tray_capsule_palette


PIXEL_FORMAT_32BPP_ARGB = 0x0026200A
PIXEL_FORMAT_32BPP_PARGB = 0x000E200B
SMOOTHING_MODE_ANTIALIAS = 4
INTERPOLATION_HIGH_QUALITY_BICUBIC = 7
PIXEL_OFFSET_MODE_HIGH_QUALITY = 4
TEXT_RENDERING_ANTIALIAS_GRIDFIT = 3
TEXT_RENDERING_ANTIALIAS = 4
STRING_ALIGNMENT_CENTER = 1
STRING_FORMAT_FLAG_NO_WRAP = 0x00001000
STRING_FORMAT_FLAG_NO_CLIP = 0x00004000
FONT_STYLE_BOLD = 1
UNIT_PIXEL = 2
COMBINE_MODE_REPLACE = 0
BI_RGB = 0
DIB_RGB_COLORS = 0


class _GdiplusStartupInput(ctypes.Structure):
    _fields_ = [
        ("GdiplusVersion", wintypes.UINT),
        ("DebugEventCallback", ctypes.c_void_p),
        ("SuppressBackgroundThread", wintypes.BOOL),
        ("SuppressExternalCodecs", wintypes.BOOL),
    ]


class _RectF(ctypes.Structure):
    _fields_ = [
        ("X", ctypes.c_float),
        ("Y", ctypes.c_float),
        ("Width", ctypes.c_float),
        ("Height", ctypes.c_float),
    ]


class _PointF(ctypes.Structure):
    _fields_ = [
        ("X", ctypes.c_float),
        ("Y", ctypes.c_float),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", _BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


class GdiplusRenderer:
    """Zero-dependency GDI+ renderer producing Win32 HICON and layered HBITMAP."""

    def __init__(self) -> None:
        self._gdiplus = ctypes.WinDLL("gdiplus", use_last_error=True)
        self._gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._configure_signatures()

        self._token = ctypes.c_size_t(0)
        startup_input = _GdiplusStartupInput(1, None, False, False)
        status = self._gdiplus.GdiplusStartup(
            ctypes.byref(self._token),
            ctypes.byref(startup_input),
            None,
        )
        if status != 0:
            raise OSError(f"GdiplusStartup failed with status {status}")

    def _configure_signatures(self) -> None:
        gp = self._gdiplus
        gp.GdiplusStartup.argtypes = [
            ctypes.POINTER(ctypes.c_size_t),
            ctypes.POINTER(_GdiplusStartupInput),
            ctypes.c_void_p,
        ]
        gp.GdiplusStartup.restype = ctypes.c_int

        gp.GdiplusShutdown.argtypes = [ctypes.c_size_t]
        gp.GdiplusShutdown.restype = None

        gp.GdipCreateBitmapFromScan0.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        gp.GdipCreateBitmapFromScan0.restype = ctypes.c_int

        gp.GdipDisposeImage.argtypes = [ctypes.c_void_p]
        gp.GdipDisposeImage.restype = ctypes.c_int

        gp.GdipCreateHICONFromBitmap.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.HICON),
        ]
        gp.GdipCreateHICONFromBitmap.restype = ctypes.c_int

        gp.GdipGetImageGraphicsContext.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        gp.GdipGetImageGraphicsContext.restype = ctypes.c_int

        gp.GdipDeleteGraphics.argtypes = [ctypes.c_void_p]
        gp.GdipDeleteGraphics.restype = ctypes.c_int

        gp.GdipGraphicsClear.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        gp.GdipGraphicsClear.restype = ctypes.c_int

        gp.GdipSetSmoothingMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        gp.GdipSetSmoothingMode.restype = ctypes.c_int

        gp.GdipSetInterpolationMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        gp.GdipSetInterpolationMode.restype = ctypes.c_int

        gp.GdipSetPixelOffsetMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        gp.GdipSetPixelOffsetMode.restype = ctypes.c_int

        gp.GdipSetTextRenderingHint.argtypes = [ctypes.c_void_p, ctypes.c_int]
        gp.GdipSetTextRenderingHint.restype = ctypes.c_int

        gp.GdipDrawImageRectI.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        gp.GdipDrawImageRectI.restype = ctypes.c_int

        gp.GdipCreateSolidFill.argtypes = [
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        gp.GdipCreateSolidFill.restype = ctypes.c_int

        gp.GdipDeleteBrush.argtypes = [ctypes.c_void_p]
        gp.GdipDeleteBrush.restype = ctypes.c_int

        gp.GdipCreatePen1.argtypes = [
            ctypes.c_uint32,
            ctypes.c_float,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        gp.GdipCreatePen1.restype = ctypes.c_int

        gp.GdipDeletePen.argtypes = [ctypes.c_void_p]
        gp.GdipDeletePen.restype = ctypes.c_int

        gp.GdipCreatePath.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
        gp.GdipCreatePath.restype = ctypes.c_int

        gp.GdipDeletePath.argtypes = [ctypes.c_void_p]
        gp.GdipDeletePath.restype = ctypes.c_int

        gp.GdipAddPathArc.argtypes = [
            ctypes.c_void_p,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
        ]
        gp.GdipAddPathArc.restype = ctypes.c_int

        gp.GdipClosePathFigure.argtypes = [ctypes.c_void_p]
        gp.GdipClosePathFigure.restype = ctypes.c_int

        gp.GdipFillPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        gp.GdipFillPath.restype = ctypes.c_int

        gp.GdipDrawPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        gp.GdipDrawPath.restype = ctypes.c_int

        gp.GdipFillPolygon.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.POINTER(_PointF),
            ctypes.c_int,
            ctypes.c_int,
        ]
        gp.GdipFillPolygon.restype = ctypes.c_int

        gp.GdipSetClipRect.argtypes = [
            ctypes.c_void_p,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_float,
            ctypes.c_int,
        ]
        gp.GdipSetClipRect.restype = ctypes.c_int

        gp.GdipResetClip.argtypes = [ctypes.c_void_p]
        gp.GdipResetClip.restype = ctypes.c_int

        gp.GdipCreateFontFamilyFromName.argtypes = [
            wintypes.LPCWSTR,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        gp.GdipCreateFontFamilyFromName.restype = ctypes.c_int

        gp.GdipGetGenericFontFamilySansSerif.argtypes = [
            ctypes.POINTER(ctypes.c_void_p),
        ]
        gp.GdipGetGenericFontFamilySansSerif.restype = ctypes.c_int

        gp.GdipDeleteFontFamily.argtypes = [ctypes.c_void_p]
        gp.GdipDeleteFontFamily.restype = ctypes.c_int

        gp.GdipCreateFont.argtypes = [
            ctypes.c_void_p,
            ctypes.c_float,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        gp.GdipCreateFont.restype = ctypes.c_int

        gp.GdipDeleteFont.argtypes = [ctypes.c_void_p]
        gp.GdipDeleteFont.restype = ctypes.c_int

        gp.GdipCreateStringFormat.argtypes = [
            ctypes.c_int,
            wintypes.WORD,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        gp.GdipCreateStringFormat.restype = ctypes.c_int

        gp.GdipDeleteStringFormat.argtypes = [ctypes.c_void_p]
        gp.GdipDeleteStringFormat.restype = ctypes.c_int

        gp.GdipSetStringFormatAlign.argtypes = [ctypes.c_void_p, ctypes.c_int]
        gp.GdipSetStringFormatAlign.restype = ctypes.c_int

        gp.GdipSetStringFormatLineAlign.argtypes = [ctypes.c_void_p, ctypes.c_int]
        gp.GdipSetStringFormatLineAlign.restype = ctypes.c_int

        gp.GdipDrawString.argtypes = [
            ctypes.c_void_p,
            wintypes.LPCWSTR,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.POINTER(_RectF),
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        gp.GdipDrawString.restype = ctypes.c_int

        self._gdi32.CreateDIBSection.argtypes = [
            wintypes.HDC,
            ctypes.POINTER(_BITMAPINFO),
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.HANDLE,
            wintypes.DWORD,
        ]
        self._gdi32.CreateDIBSection.restype = wintypes.HBITMAP

        self._gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        self._gdi32.DeleteObject.restype = wintypes.BOOL

        self._user32.DestroyIcon.argtypes = [wintypes.HICON]
        self._user32.DestroyIcon.restype = wintypes.BOOL

    def close(self) -> None:
        if self._token.value:
            self._gdiplus.GdiplusShutdown(self._token.value)
            self._token.value = 0

    def destroy_icon(self, hicon: int) -> None:
        if hicon:
            self._user32.DestroyIcon(hicon)

    def destroy_bitmap(self, hbitmap: int) -> None:
        if hbitmap:
            self._gdi32.DeleteObject(hbitmap)

    def _make_rounded_rect_path(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        radius: float,
    ) -> ctypes.c_void_p:
        gp = self._gdiplus
        path = ctypes.c_void_p()
        gp.GdipCreatePath(0, ctypes.byref(path))
        r = max(0.5, min(radius, width / 2.0, height / 2.0))
        d = r * 2.0
        gp.GdipAddPathArc(path, x, y, d, d, 180.0, 90.0)
        gp.GdipAddPathArc(path, x + width - d, y, d, d, 270.0, 90.0)
        gp.GdipAddPathArc(path, x + width - d, y + height - d, d, d, 0.0, 90.0)
        gp.GdipAddPathArc(path, x, y + height - d, d, d, 90.0, 90.0)
        gp.GdipClosePathFigure(path)
        return path

    def _fill_rounded_rect(
        self,
        graphics: ctypes.c_void_p,
        x: float,
        y: float,
        width: float,
        height: float,
        radius: float,
        color: int,
    ) -> None:
        if width <= 0.2 or height <= 0.2:
            return
        gp = self._gdiplus
        path = self._make_rounded_rect_path(x, y, width, height, radius)
        brush = ctypes.c_void_p()
        gp.GdipCreateSolidFill(color, ctypes.byref(brush))
        try:
            gp.GdipFillPath(graphics, brush, path)
        finally:
            gp.GdipDeleteBrush(brush)
            gp.GdipDeletePath(path)

    def _stroke_rounded_rect(
        self,
        graphics: ctypes.c_void_p,
        x: float,
        y: float,
        width: float,
        height: float,
        radius: float,
        color: int,
        stroke_width: float,
    ) -> None:
        gp = self._gdiplus
        path = self._make_rounded_rect_path(x, y, width, height, radius)
        pen = ctypes.c_void_p()
        gp.GdipCreatePen1(color, stroke_width, UNIT_PIXEL, ctypes.byref(pen))
        try:
            gp.GdipDrawPath(graphics, pen, path)
        finally:
            gp.GdipDeletePen(pen)
            gp.GdipDeletePath(path)

    def _draw_bolt(
        self,
        graphics: ctypes.c_void_p,
        x: float,
        y: float,
        width: float,
        height: float,
        color: int,
    ) -> None:
        gp = self._gdiplus
        points = (
            _PointF(x + width * 0.62, y),
            _PointF(x + width * 0.12, y + height * 0.54),
            _PointF(x + width * 0.48, y + height * 0.54),
            _PointF(x + width * 0.34, y + height),
            _PointF(x + width * 0.90, y + height * 0.44),
            _PointF(x + width * 0.54, y + height * 0.44),
        )
        point_array = (_PointF * len(points))(*points)
        brush = ctypes.c_void_p()
        gp.GdipCreateSolidFill(color, ctypes.byref(brush))
        try:
            gp.GdipFillPolygon(graphics, brush, point_array, len(points), 0)
        finally:
            gp.GdipDeleteBrush(brush)

    def _create_font_family(self) -> ctypes.c_void_p:
        gp = self._gdiplus
        family = ctypes.c_void_p()
        for name in ("Segoe UI", "Arial", "Segoe UI Variable Display"):
            if gp.GdipCreateFontFamilyFromName(name, None, ctypes.byref(family)) == 0:
                return family
        gp.GdipGetGenericFontFamilySansSerif(ctypes.byref(family))
        return family

    def _draw_capsule(
        self,
        graphics: ctypes.c_void_p,
        snapshot: BatterySnapshot,
        palette: dict[str, int],
        *,
        x: float,
        y: float,
        body_w: float,
        body_h: float,
        cap_w: float,
        cap_gap: float,
        stroke_w: float,
        inner_pad: float,
        font_scale: float = 0.60,
        interior_bg: int | None = None,
        unified_text_color: int | None = None,
    ) -> None:
        gp = self._gdiplus
        radius = body_h * 0.27

        # Optional opaque interior backdrop (isolates tray icon from taskbar color)
        if interior_bg is not None:
            self._fill_rounded_rect(
                graphics,
                x,
                y,
                body_w,
                body_h,
                radius,
                interior_bg,
            )

        # Outer capsule border
        self._stroke_rounded_rect(
            graphics,
            x,
            y,
            body_w,
            body_h,
            radius,
            palette["outline"],
            stroke_w,
        )

        # Positive terminal cap on the right
        cap_h = body_h * 0.40
        cap_x = x + body_w + cap_gap
        cap_y = y + (body_h - cap_h) / 2.0
        self._fill_rounded_rect(
            graphics,
            cap_x,
            cap_y,
            cap_w,
            cap_h,
            cap_w * 0.45,
            palette["outline"],
        )

        # Proportional inner fill
        fill_area_x = x + inner_pad
        fill_area_y = y + inner_pad
        fill_area_w = max(0.0, body_w - inner_pad * 2.0)
        fill_area_h = max(0.0, body_h - inner_pad * 2.0)
        fill_w = fill_area_w * (snapshot.level / 100.0) if snapshot.connected else 0.0
        if fill_w > 0.5:
            fill_radius = min(fill_area_h * 0.22, fill_w / 2.0)
            self._fill_rounded_rect(
                graphics,
                fill_area_x,
                fill_area_y,
                fill_w,
                fill_area_h,
                fill_radius,
                palette["fill"],
            )

        # Centered percentage label (unified color for tray, or split-color for floating)
        label = str(snapshot.level) if snapshot.connected else "--"
        if len(label) >= 3:
            pixel_size = max(
                7.0,
                min(body_h * (font_scale * 0.84), body_w * 0.44),
            )
        else:
            pixel_size = max(7.0, min(body_h * font_scale, body_w * 0.68))

        family = self._create_font_family()
        font = ctypes.c_void_p()
        string_format = ctypes.c_void_p()
        base_text_color = (
            unified_text_color
            if unified_text_color is not None
            else palette["text_unfilled"]
        )
        brush_unfilled = ctypes.c_void_p()
        brush_filled = ctypes.c_void_p()
        gp.GdipCreateFont(family, pixel_size, FONT_STYLE_BOLD, UNIT_PIXEL, ctypes.byref(font))
        gp.GdipCreateStringFormat(
            STRING_FORMAT_FLAG_NO_WRAP | STRING_FORMAT_FLAG_NO_CLIP,
            0,
            ctypes.byref(string_format),
        )
        gp.GdipSetStringFormatAlign(string_format, STRING_ALIGNMENT_CENTER)
        gp.GdipSetStringFormatLineAlign(string_format, STRING_ALIGNMENT_CENTER)
        gp.GdipCreateSolidFill(base_text_color, ctypes.byref(brush_unfilled))
        if unified_text_color is None:
            gp.GdipCreateSolidFill(palette["text_filled"], ctypes.byref(brush_filled))

        text_rect = _RectF(x, y + body_h * 0.03, body_w, body_h)
        shadow_brush = ctypes.c_void_p()
        try:
            if unified_text_color is not None:
                gp.GdipCreateSolidFill(0xC8000000, ctypes.byref(shadow_brush))
                shadow_offset = max(0.8, body_h * 0.035)
                for ox, oy in (
                    (0.0, shadow_offset),
                    (shadow_offset * 0.65, shadow_offset * 0.65),
                    (-shadow_offset * 0.65, shadow_offset * 0.65),
                ):
                    shadow_rect = _RectF(
                        x + ox,
                        y + body_h * 0.03 + oy,
                        body_w,
                        body_h,
                    )
                    gp.GdipDrawString(
                        graphics,
                        label,
                        -1,
                        font,
                        ctypes.byref(shadow_rect),
                        string_format,
                        shadow_brush,
                    )
            gp.GdipDrawString(
                graphics,
                label,
                -1,
                font,
                ctypes.byref(text_rect),
                string_format,
                brush_unfilled,
            )
            if unified_text_color is None and fill_w > 0.5:
                gp.GdipSetClipRect(
                    graphics,
                    fill_area_x,
                    y,
                    fill_w,
                    body_h,
                    COMBINE_MODE_REPLACE,
                )
                gp.GdipDrawString(
                    graphics,
                    label,
                    -1,
                    font,
                    ctypes.byref(text_rect),
                    string_format,
                    brush_filled,
                )
                gp.GdipResetClip(graphics)
        finally:
            if shadow_brush.value:
                gp.GdipDeleteBrush(shadow_brush)
            if brush_filled.value:
                gp.GdipDeleteBrush(brush_filled)
            gp.GdipDeleteBrush(brush_unfilled)
            gp.GdipDeleteStringFormat(string_format)
            gp.GdipDeleteFont(font)
            gp.GdipDeleteFontFamily(family)

    def render_tray_icon(
        self,
        snapshot: BatterySnapshot,
        *,
        size: int = 32,
        light_theme: bool = False,
    ) -> int:
        """Render a large, high-contrast battery capsule to a 32-bit ARGB HICON."""
        size = max(16, min(128, int(size)))
        gp = self._gdiplus
        palette = tray_capsule_palette(snapshot, light_theme=light_theme)

        # Render at 4x resolution and bicubic-downsample to exact taskbar size for crispness.
        hi_size = size * 4
        hi_bitmap = ctypes.c_void_p()
        status = gp.GdipCreateBitmapFromScan0(
            hi_size,
            hi_size,
            0,
            PIXEL_FORMAT_32BPP_ARGB,
            None,
            ctypes.byref(hi_bitmap),
        )
        if status != 0:
            raise OSError(f"GdipCreateBitmapFromScan0 failed: {status}")

        out_bitmap = ctypes.c_void_p()
        hi_graphics = ctypes.c_void_p()
        out_graphics = ctypes.c_void_p()
        hicon = wintypes.HICON(0)
        try:
            gp.GdipGetImageGraphicsContext(hi_bitmap, ctypes.byref(hi_graphics))
            gp.GdipGraphicsClear(hi_graphics, 0x00000000)
            gp.GdipSetSmoothingMode(hi_graphics, SMOOTHING_MODE_ANTIALIAS)
            gp.GdipSetPixelOffsetMode(hi_graphics, PIXEL_OFFSET_MODE_HIGH_QUALITY)
            gp.GdipSetTextRenderingHint(hi_graphics, TEXT_RENDERING_ANTIALIAS)

            stroke_w = hi_size * 0.060
            cap_w = hi_size * 0.068
            cap_gap = hi_size * 0.030
            margin_x = stroke_w * 0.60
            body_w = hi_size - margin_x - cap_w - cap_gap - hi_size * 0.012
            body_h = hi_size * 0.74
            body_y = (hi_size - body_h) / 2.0
            inner_pad = stroke_w * 1.15

            self._draw_capsule(
                hi_graphics,
                snapshot,
                palette,
                x=margin_x,
                y=body_y,
                body_w=body_w,
                body_h=body_h,
                cap_w=cap_w,
                cap_gap=cap_gap,
                stroke_w=stroke_w,
                inner_pad=inner_pad,
                font_scale=0.70,
                interior_bg=palette["interior"],
                unified_text_color=palette["text"],
            )

            status = gp.GdipCreateBitmapFromScan0(
                size,
                size,
                0,
                PIXEL_FORMAT_32BPP_ARGB,
                None,
                ctypes.byref(out_bitmap),
            )
            if status != 0:
                raise OSError(f"GdipCreateBitmapFromScan0 failed: {status}")

            gp.GdipGetImageGraphicsContext(out_bitmap, ctypes.byref(out_graphics))
            gp.GdipGraphicsClear(out_graphics, 0x00000000)
            gp.GdipSetSmoothingMode(out_graphics, SMOOTHING_MODE_ANTIALIAS)
            gp.GdipSetInterpolationMode(
                out_graphics, INTERPOLATION_HIGH_QUALITY_BICUBIC
            )
            gp.GdipSetPixelOffsetMode(out_graphics, PIXEL_OFFSET_MODE_HIGH_QUALITY)
            gp.GdipDrawImageRectI(out_graphics, hi_bitmap, 0, 0, size, size)

            status = gp.GdipCreateHICONFromBitmap(out_bitmap, ctypes.byref(hicon))
            if status != 0 or not hicon.value:
                raise OSError(f"GdipCreateHICONFromBitmap failed: {status}")
            return int(hicon.value)
        finally:
            if out_graphics.value:
                gp.GdipDeleteGraphics(out_graphics)
            if hi_graphics.value:
                gp.GdipDeleteGraphics(hi_graphics)
            if out_bitmap.value:
                gp.GdipDisposeImage(out_bitmap)
            gp.GdipDisposeImage(hi_bitmap)

    def render_floating_capsule(
        self,
        snapshot: BatterySnapshot,
        *,
        scale: float = 1.0,
        light_theme: bool = False,
        taskbar_style: bool = False,
        hovered: bool = False,
        max_height: int | None = None,
    ) -> tuple[int, int, int]:
        """Render the floating or taskbar-docked capsule into a premultiplied DIB HBITMAP."""
        scale = max(0.75, min(3.0, float(scale)))
        palette = capsule_palette(snapshot, light_theme=light_theme)

        if taskbar_style:
            pad_x = 9.0 * scale
            pad_y = 6.0 * scale
            body_h = 23.0 * scale
            if max_height is not None and max_height > 16:
                available_h = max(14.0, float(max_height) - pad_y * 2.0)
                if body_h > available_h:
                    body_h = available_h
        else:
            pad_x = 11.0 * scale
            pad_y = 7.0 * scale
            body_h = 22.0 * scale

        body_w = body_h * 2.25
        cap_w = max(2.0, 2.5 * scale)
        cap_gap = max(1.5, 2.0 * scale)
        bolt_w = (12.0 * scale) if snapshot.charging else 0.0
        bolt_gap = (5.0 * scale) if snapshot.charging else 0.0

        width = int(math.ceil(pad_x * 2.0 + bolt_w + bolt_gap + body_w + cap_gap + cap_w))
        height = int(math.ceil(pad_y * 2.0 + body_h))

        bmi = _BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB

        bits = ctypes.c_void_p()
        hbitmap = self._gdi32.CreateDIBSection(
            None,
            ctypes.byref(bmi),
            DIB_RGB_COLORS,
            ctypes.byref(bits),
            None,
            0,
        )
        if not hbitmap:
            raise OSError("CreateDIBSection failed")

        gp = self._gdiplus
        bitmap = ctypes.c_void_p()
        graphics = ctypes.c_void_p()
        try:
            status = gp.GdipCreateBitmapFromScan0(
                width,
                height,
                width * 4,
                PIXEL_FORMAT_32BPP_PARGB,
                bits,
                ctypes.byref(bitmap),
            )
            if status != 0:
                raise OSError(f"GdipCreateBitmapFromScan0 failed: {status}")

            gp.GdipGetImageGraphicsContext(bitmap, ctypes.byref(graphics))
            gp.GdipGraphicsClear(graphics, 0x00000000)
            gp.GdipSetSmoothingMode(graphics, SMOOTHING_MODE_ANTIALIAS)
            gp.GdipSetTextRenderingHint(graphics, TEXT_RENDERING_ANTIALIAS)

            pill_inset = max(1.0, 1.0 * scale)
            if taskbar_style:
                # Windows 11 taskbar button corner radius; alpha=1 ensures reliable mouse hit-testing.
                btn_radius = min(6.0 * scale, (height - pill_inset * 2.0) / 2.0)
                if hovered:
                    hover_bg = 0x14000000 if light_theme else 0x1AFFFFFF
                    hover_border = 0x1C000000 if light_theme else 0x26FFFFFF
                    self._fill_rounded_rect(
                        graphics,
                        pill_inset,
                        pill_inset,
                        width - pill_inset * 2.0,
                        height - pill_inset * 2.0,
                        btn_radius,
                        hover_bg,
                    )
                    self._stroke_rounded_rect(
                        graphics,
                        pill_inset,
                        pill_inset,
                        width - pill_inset * 2.0,
                        height - pill_inset * 2.0,
                        btn_radius,
                        hover_border,
                        max(1.0, 1.0 * scale),
                    )
                else:
                    self._fill_rounded_rect(
                        graphics,
                        pill_inset,
                        pill_inset,
                        width - pill_inset * 2.0,
                        height - pill_inset * 2.0,
                        btn_radius,
                        0x01000000,
                    )
            else:
                pill_radius = (height - pill_inset * 2.0) / 2.0
                self._fill_rounded_rect(
                    graphics,
                    pill_inset,
                    pill_inset,
                    width - pill_inset * 2.0,
                    height - pill_inset * 2.0,
                    pill_radius,
                    palette["pill_bg"],
                )
                self._stroke_rounded_rect(
                    graphics,
                    pill_inset,
                    pill_inset,
                    width - pill_inset * 2.0,
                    height - pill_inset * 2.0,
                    pill_radius,
                    palette["pill_border"],
                    max(1.0, 1.0 * scale),
                )

            cursor_x = pad_x
            if snapshot.charging:
                bolt_h = body_h * 0.74
                bolt_y = (height - bolt_h) / 2.0
                self._draw_bolt(
                    graphics,
                    cursor_x,
                    bolt_y,
                    bolt_w,
                    bolt_h,
                    palette["bolt"],
                )
                cursor_x += bolt_w + bolt_gap

            stroke_w = max(1.3, 1.45 * scale)
            inner_pad = max(2.2, 2.4 * scale)
            self._draw_capsule(
                graphics,
                snapshot,
                palette,
                x=cursor_x,
                y=pad_y,
                body_w=body_w,
                body_h=body_h,
                cap_w=cap_w,
                cap_gap=cap_gap,
                stroke_w=stroke_w,
                inner_pad=inner_pad,
                font_scale=0.68,
                interior_bg=palette["interior"],
                unified_text_color=palette["text"],
            )
            return int(hbitmap), width, height
        except Exception:
            self.destroy_bitmap(int(hbitmap))
            raise
        finally:
            if graphics.value:
                gp.GdipDeleteGraphics(graphics)
            if bitmap.value:
                gp.GdipDisposeImage(bitmap)
