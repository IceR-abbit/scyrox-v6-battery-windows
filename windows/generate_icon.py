"""Generate the multi-resolution Windows .ico asset for Scyrox V6 Battery.

Uses Windows GDI+ (via ctypes) and Python stdlib (struct/zlib) with zero
third-party dependencies. Draws at 1024x1024 and downsamples with high-quality
bicubic interpolation into 16, 24, 32, 48, 64, 128, and 256 px icon frames.
"""

from __future__ import annotations

import ctypes
import math
import struct
import zlib
from ctypes import wintypes
from pathlib import Path


PIXEL_FORMAT_32BPP_ARGB = 0x0026200A
SMOOTHING_MODE_ANTIALIAS = 4
INTERPOLATION_HIGH_QUALITY_BICUBIC = 7
PIXEL_OFFSET_MODE_HIGH_QUALITY = 4
WRAP_MODE_TILE_FLIP_XY = 3
UNIT_PIXEL = 2
IMAGE_LOCK_MODE_READ = 1


class _GdiplusStartupInput(ctypes.Structure):
    _fields_ = [
        ("GdiplusVersion", wintypes.UINT),
        ("DebugEventCallback", ctypes.c_void_p),
        ("SuppressBackgroundThread", wintypes.BOOL),
        ("SuppressExternalCodecs", wintypes.BOOL),
    ]


class _PointF(ctypes.Structure):
    _fields_ = [("X", ctypes.c_float), ("Y", ctypes.c_float)]


class _Rect(ctypes.Structure):
    _fields_ = [
        ("X", ctypes.c_int),
        ("Y", ctypes.c_int),
        ("Width", ctypes.c_int),
        ("Height", ctypes.c_int),
    ]


class _RectF(ctypes.Structure):
    _fields_ = [
        ("X", ctypes.c_float),
        ("Y", ctypes.c_float),
        ("Width", ctypes.c_float),
        ("Height", ctypes.c_float),
    ]


class _BitmapData(ctypes.Structure):
    _fields_ = [
        ("Width", wintypes.UINT),
        ("Height", wintypes.UINT),
        ("Stride", ctypes.c_int),
        ("PixelFormat", ctypes.c_int),
        ("Scan0", ctypes.c_void_p),
        ("Reserved", ctypes.c_size_t),
    ]


def _setup_gdiplus():
    gp = ctypes.WinDLL("gdiplus", use_last_error=True)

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

    gp.GdipCreateSolidFill.argtypes = [
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    gp.GdipCreateSolidFill.restype = ctypes.c_int

    gp.GdipCreateLineBrush.argtypes = [
        ctypes.POINTER(_PointF),
        ctypes.POINTER(_PointF),
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    gp.GdipCreateLineBrush.restype = ctypes.c_int

    gp.GdipCreatePathGradientFromPath.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    gp.GdipCreatePathGradientFromPath.restype = ctypes.c_int
    gp.GdipSetPathGradientCenterColor.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    gp.GdipSetPathGradientCenterColor.restype = ctypes.c_int
    gp.GdipSetPathGradientSurroundColorsWithCount.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_int),
    ]
    gp.GdipSetPathGradientSurroundColorsWithCount.restype = ctypes.c_int

    gp.GdipDeleteBrush.argtypes = [ctypes.c_void_p]
    gp.GdipDeleteBrush.restype = ctypes.c_int

    gp.GdipCreatePen1.argtypes = [
        ctypes.c_uint32,
        ctypes.c_float,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    gp.GdipCreatePen1.restype = ctypes.c_int
    gp.GdipCreatePen2.argtypes = [
        ctypes.c_void_p,
        ctypes.c_float,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    gp.GdipCreatePen2.restype = ctypes.c_int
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
    gp.GdipAddPathEllipse.argtypes = [
        ctypes.c_void_p,
        ctypes.c_float,
        ctypes.c_float,
        ctypes.c_float,
        ctypes.c_float,
    ]
    gp.GdipAddPathEllipse.restype = ctypes.c_int
    gp.GdipAddPathPolygon.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_PointF),
        ctypes.c_int,
    ]
    gp.GdipAddPathPolygon.restype = ctypes.c_int
    gp.GdipClosePathFigure.argtypes = [ctypes.c_void_p]
    gp.GdipClosePathFigure.restype = ctypes.c_int

    gp.GdipFillPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    gp.GdipFillPath.restype = ctypes.c_int
    gp.GdipDrawPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    gp.GdipDrawPath.restype = ctypes.c_int
    gp.GdipSetClipPath.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    gp.GdipSetClipPath.restype = ctypes.c_int
    gp.GdipResetClip.argtypes = [ctypes.c_void_p]
    gp.GdipResetClip.restype = ctypes.c_int

    gp.GdipDrawImageRectI.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    ]
    gp.GdipDrawImageRectI.restype = ctypes.c_int

    gp.GdipBitmapLockBits.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_Rect),
        wintypes.UINT,
        ctypes.c_int,
        ctypes.POINTER(_BitmapData),
    ]
    gp.GdipBitmapLockBits.restype = ctypes.c_int
    gp.GdipBitmapUnlockBits.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_BitmapData),
    ]
    gp.GdipBitmapUnlockBits.restype = ctypes.c_int

    return gp


def _rounded_rect_path(gp, x: float, y: float, w: float, h: float, r: float):
    path = ctypes.c_void_p()
    gp.GdipCreatePath(0, ctypes.byref(path))
    r = max(0.5, min(r, w / 2.0, h / 2.0))
    d = r * 2.0
    gp.GdipAddPathArc(path, x, y, d, d, 180.0, 90.0)
    gp.GdipAddPathArc(path, x + w - d, y, d, d, 270.0, 90.0)
    gp.GdipAddPathArc(path, x + w - d, y + h - d, d, d, 0.0, 90.0)
    gp.GdipAddPathArc(path, x, y + h - d, d, d, 90.0, 90.0)
    gp.GdipClosePathFigure(path)
    return path


def _polygon_path(gp, pts: list[tuple[float, float]]):
    path = ctypes.c_void_p()
    gp.GdipCreatePath(0, ctypes.byref(path))
    arr = (_PointF * len(pts))(*(_PointF(x, y) for x, y in pts))
    gp.GdipAddPathPolygon(path, arr, len(pts))
    gp.GdipClosePathFigure(path)
    return path


def _draw_master_artwork(gp, size: int = 1024):
    """Draw the Scyrox-inspired S + Battery Capsule emblem at high resolution."""
    bitmap = ctypes.c_void_p()
    gp.GdipCreateBitmapFromScan0(
        size, size, 0, PIXEL_FORMAT_32BPP_ARGB, None, ctypes.byref(bitmap)
    )
    graphics = ctypes.c_void_p()
    gp.GdipGetImageGraphicsContext(bitmap, ctypes.byref(graphics))
    gp.GdipGraphicsClear(graphics, 0x00000000)
    gp.GdipSetSmoothingMode(graphics, SMOOTHING_MODE_ANTIALIAS)
    gp.GdipSetPixelOffsetMode(graphics, PIXEL_OFFSET_MODE_HIGH_QUALITY)

    s = float(size)
    margin = s * 0.06
    card_w = s - margin * 2.0
    card_h = s - margin * 2.0
    card_r = card_w * 0.235

    card_path = _rounded_rect_path(gp, margin, margin, card_w, card_h, card_r)

    # 1. Soft drop shadow underneath the rounded squircle
    shadow_path = _rounded_rect_path(
        gp, margin, margin + s * 0.018, card_w, card_h, card_r
    )
    shadow_brush = ctypes.c_void_p()
    gp.GdipCreateSolidFill(0x52000000, ctypes.byref(shadow_brush))
    gp.GdipFillPath(graphics, shadow_brush, shadow_path)
    gp.GdipDeleteBrush(shadow_brush)
    gp.GdipDeletePath(shadow_path)

    # 2. Dark matte carbon base plate with subtle diagonal sheen
    base_brush = ctypes.c_void_p()
    gp.GdipCreateLineBrush(
        ctypes.byref(_PointF(margin, margin)),
        ctypes.byref(_PointF(margin + card_w, margin + card_h)),
        0xFF232730,
        0xFF0E1015,
        WRAP_MODE_TILE_FLIP_XY,
        ctypes.byref(base_brush),
    )
    gp.GdipFillPath(graphics, base_brush, card_path)
    gp.GdipDeleteBrush(base_brush)

    # Clip interior decorations to the rounded squircle
    gp.GdipSetClipPath(graphics, card_path, 0)

    # 3. Ambient Scyrox volt glow (#DAFF01) centered behind the S emblem
    glow_path = ctypes.c_void_p()
    gp.GdipCreatePath(0, ctypes.byref(glow_path))
    gp.GdipAddPathEllipse(
        glow_path, s * 0.14, s * 0.04, s * 0.72, s * 0.72
    )
    glow_brush = ctypes.c_void_p()
    gp.GdipCreatePathGradientFromPath(glow_path, ctypes.byref(glow_brush))
    gp.GdipSetPathGradientCenterColor(glow_brush, 0x36DAFF01)
    surround = (ctypes.c_uint32 * 1)(0x00DAFF01)
    count = ctypes.c_int(1)
    gp.GdipSetPathGradientSurroundColorsWithCount(
        glow_brush, surround, ctypes.byref(count)
    )
    gp.GdipFillPath(graphics, glow_brush, glow_path)
    gp.GdipDeleteBrush(glow_brush)
    gp.GdipDeletePath(glow_path)

    # Subtle diagonal speed-line accents in top-left & bottom-right corners
    accent_brush = ctypes.c_void_p()
    gp.GdipCreateSolidFill(0x0DFFFFFF, ctypes.byref(accent_brush))
    stripe1 = _polygon_path(
        gp,
        [
            (s * 0.05, s * 0.34),
            (s * 0.34, s * 0.05),
            (s * 0.44, s * 0.05),
            (s * 0.05, s * 0.44),
        ],
    )
    gp.GdipFillPath(graphics, accent_brush, stripe1)
    gp.GdipDeletePath(stripe1)
    gp.GdipDeleteBrush(accent_brush)

    # 4. Scyrox-inspired sharp geometric "S" emblem
    # Point-symmetric around (0.50, 0.425) with a crisp diagonal energy split
    # so it reads unmistakably as both the Scyrox "S" and a power/bolt mark.
    cx, cy = 0.50, 0.425

    def mirror_180(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [(2.0 * cx - x, 2.0 * cy - y) for x, y in pts]

    def scale_pts(
        norm_pts: list[tuple[float, float]], dx: float = 0.0, dy: float = 0.0
    ):
        return [(x * s + dx, y * s + dy) for x, y in norm_pts]

    # Upper blade of the geometric S (top bar -> slanted left leg -> center bar)
    # Mirroring around (0.50, 0.425) leaves a clean parallel diagonal split in the middle.
    s_upper = [
        (0.320, 0.175),
        (0.755, 0.175),
        (0.700, 0.275),
        (0.390, 0.275),
        (0.335, 0.375),
        (0.510, 0.375),
        (0.455, 0.475),
        (0.255, 0.475),
        (0.210, 0.395),
    ]
    s_lower = mirror_180(s_upper)

    # Crisp dark shadow under the S mark for depth
    s_shadow_brush = ctypes.c_void_p()
    gp.GdipCreateSolidFill(0x78000000, ctypes.byref(s_shadow_brush))
    for poly in (s_upper, s_lower):
        p = _polygon_path(gp, scale_pts(poly, dy=s * 0.018))
        gp.GdipFillPath(graphics, s_shadow_brush, p)
        gp.GdipDeletePath(p)
    gp.GdipDeleteBrush(s_shadow_brush)

    # Signature Scyrox Neon Volt gradient (#EEFF41 -> #C8F700)
    volt_brush = ctypes.c_void_p()
    gp.GdipCreateLineBrush(
        ctypes.byref(_PointF(s * 0.22, s * 0.17)),
        ctypes.byref(_PointF(s * 0.78, s * 0.68)),
        0xFFF0FF42,
        0xFFC4F500,
        WRAP_MODE_TILE_FLIP_XY,
        ctypes.byref(volt_brush),
    )
    for poly in (s_upper, s_lower):
        p = _polygon_path(gp, scale_pts(poly))
        gp.GdipFillPath(graphics, volt_brush, p)
        gp.GdipDeletePath(p)
    gp.GdipDeleteBrush(volt_brush)

    # 5. Sleek horizontal battery capsule indicator centered at the bottom
    cap_w = s * 0.46
    cap_h = s * 0.118
    nub_gap = s * 0.018
    nub_w = s * 0.034
    total_battery_w = cap_w + nub_gap + nub_w
    cap_x = (s - total_battery_w) / 2.0
    cap_y = s * 0.752
    cap_r = cap_h * 0.35
    stroke_w = s * 0.020

    # Dark recess behind capsule
    recess_path = _rounded_rect_path(gp, cap_x, cap_y, cap_w, cap_h, cap_r)
    recess_brush = ctypes.c_void_p()
    gp.GdipCreateSolidFill(0xC0090B0E, ctypes.byref(recess_brush))
    gp.GdipFillPath(graphics, recess_brush, recess_path)
    gp.GdipDeleteBrush(recess_brush)

    # Capsule border (crisp cool white)
    outline_pen = ctypes.c_void_p()
    gp.GdipCreatePen1(0xFFE8ECF2, stroke_w, UNIT_PIXEL, ctypes.byref(outline_pen))
    gp.GdipDrawPath(graphics, outline_pen, recess_path)
    gp.GdipDeletePen(outline_pen)
    gp.GdipDeletePath(recess_path)

    # Positive battery terminal nub on the right
    nub_h = cap_h * 0.46
    nub_x = cap_x + cap_w + nub_gap
    nub_y = cap_y + (cap_h - nub_h) / 2.0
    nub_path = _rounded_rect_path(gp, nub_x, nub_y, nub_w, nub_h, nub_w * 0.45)
    nub_brush = ctypes.c_void_p()
    gp.GdipCreateSolidFill(0xFFE8ECF2, ctypes.byref(nub_brush))
    gp.GdipFillPath(graphics, nub_brush, nub_path)
    gp.GdipDeleteBrush(nub_brush)
    gp.GdipDeletePath(nub_path)

    # Glowing Scyrox volt charge bar inside the capsule (~78% filled)
    pad = stroke_w * 1.18
    fill_x = cap_x + pad
    fill_y = cap_y + pad
    fill_w = (cap_w - pad * 2.0) * 0.78
    fill_h = cap_h - pad * 2.0
    fill_path = _rounded_rect_path(gp, fill_x, fill_y, fill_w, fill_h, fill_h * 0.28)
    fill_brush = ctypes.c_void_p()
    gp.GdipCreateLineBrush(
        ctypes.byref(_PointF(fill_x, fill_y)),
        ctypes.byref(_PointF(fill_x + fill_w, fill_y)),
        0xFFB5EC00,
        0xFFEEFF3B,
        WRAP_MODE_TILE_FLIP_XY,
        ctypes.byref(fill_brush),
    )
    gp.GdipFillPath(graphics, fill_brush, fill_path)
    gp.GdipDeleteBrush(fill_brush)
    gp.GdipDeletePath(fill_path)

    gp.GdipResetClip(graphics)

    # 6. Clean metallic inner bezel around the outer squircle
    rim_inset = s * 0.008
    rim_path = _rounded_rect_path(
        gp,
        margin + rim_inset,
        margin + rim_inset,
        card_w - rim_inset * 2.0,
        card_h - rim_inset * 2.0,
        card_r - rim_inset,
    )
    rim_brush = ctypes.c_void_p()
    gp.GdipCreateLineBrush(
        ctypes.byref(_PointF(margin, margin)),
        ctypes.byref(_PointF(margin + card_w, margin + card_h)),
        0x48FFFFFF,
        0x16FFFFFF,
        WRAP_MODE_TILE_FLIP_XY,
        ctypes.byref(rim_brush),
    )
    rim_pen = ctypes.c_void_p()
    gp.GdipCreatePen2(rim_brush, s * 0.014, UNIT_PIXEL, ctypes.byref(rim_pen))
    gp.GdipDrawPath(graphics, rim_pen, rim_path)
    gp.GdipDeletePen(rim_pen)
    gp.GdipDeleteBrush(rim_brush)
    gp.GdipDeletePath(rim_path)

    gp.GdipDeletePath(card_path)
    gp.GdipDeleteGraphics(graphics)
    return bitmap


def _downsample_to_bgra(gp, master_bitmap, target_size: int) -> bytes:
    """High-quality bicubic downsample of master bitmap to top-down BGRA bytes."""
    scaled = ctypes.c_void_p()
    gp.GdipCreateBitmapFromScan0(
        target_size,
        target_size,
        0,
        PIXEL_FORMAT_32BPP_ARGB,
        None,
        ctypes.byref(scaled),
    )
    graphics = ctypes.c_void_p()
    gp.GdipGetImageGraphicsContext(scaled, ctypes.byref(graphics))
    try:
        gp.GdipGraphicsClear(graphics, 0x00000000)
        gp.GdipSetSmoothingMode(graphics, SMOOTHING_MODE_ANTIALIAS)
        gp.GdipSetInterpolationMode(graphics, INTERPOLATION_HIGH_QUALITY_BICUBIC)
        gp.GdipSetPixelOffsetMode(graphics, PIXEL_OFFSET_MODE_HIGH_QUALITY)
        gp.GdipDrawImageRectI(graphics, master_bitmap, 0, 0, target_size, target_size)
    finally:
        gp.GdipDeleteGraphics(graphics)

    rect = _Rect(0, 0, target_size, target_size)
    data = _BitmapData()
    gp.GdipBitmapLockBits(
        scaled,
        ctypes.byref(rect),
        IMAGE_LOCK_MODE_READ,
        PIXEL_FORMAT_32BPP_ARGB,
        ctypes.byref(data),
    )
    try:
        row_bytes = target_size * 4
        out = bytearray(target_size * row_bytes)
        stride = data.Stride
        base_addr = data.Scan0
        for y in range(target_size):
            row_ptr = base_addr + y * stride
            out[y * row_bytes : (y + 1) * row_bytes] = ctypes.string_at(
                row_ptr, row_bytes
            )
        return bytes(out)
    finally:
        gp.GdipBitmapUnlockBits(scaled, ctypes.byref(data))
        gp.GdipDisposeImage(scaled)


def _bgra_to_png(bgra: bytes, width: int, height: int) -> bytes:
    """Encode top-down BGRA pixel bytes into a standard 32-bit RGBA PNG."""
    raw = bytearray()
    row_len = width * 4
    for y in range(height):
        raw.append(0)  # filter type None
        row = bgra[y * row_len : (y + 1) * row_len]
        rgba_row = bytearray(row_len)
        rgba_row[0::4] = row[2::4]  # R
        rgba_row[1::4] = row[1::4]  # G
        rgba_row[2::4] = row[0::4]  # B
        rgba_row[3::4] = row[3::4]  # A
        raw.extend(rgba_row)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def _bgra_to_ico_dib(bgra: bytes, size: int) -> bytes:
    """Encode top-down BGRA pixel bytes into a 32-bit ICO DIB (XOR + AND mask)."""
    row_bytes = size * 4
    xor_pixels = bytearray()
    for y in range(size - 1, -1, -1):  # bottom-up DIB
        xor_pixels.extend(bgra[y * row_bytes : (y + 1) * row_bytes])

    and_stride = ((size + 31) // 32) * 4
    and_mask = bytearray(and_stride * size)
    for y in range(size):
        src_y = size - 1 - y
        for x in range(size):
            alpha = bgra[(src_y * size + x) * 4 + 3]
            if alpha == 0:
                and_mask[y * and_stride + (x // 8)] |= 0x80 >> (x % 8)

    header = struct.pack(
        "<IIIHHIIIIII",
        40,  # biSize
        size,  # biWidth
        size * 2,  # biHeight (XOR + AND)
        1,  # biPlanes
        32,  # biBitCount
        0,  # BI_RGB
        len(xor_pixels) + len(and_mask),
        0,
        0,
        0,
        0,
    )
    return header + bytes(xor_pixels) + bytes(and_mask)


def build_ico(
    output_ico: Path,
    *,
    preview_png: Path | None = None,
    sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256),
) -> None:
    gp = _setup_gdiplus()
    token = ctypes.c_size_t(0)
    startup = _GdiplusStartupInput(1, None, False, False)
    status = gp.GdiplusStartup(ctypes.byref(token), ctypes.byref(startup), None)
    if status != 0:
        raise OSError(f"GdiplusStartup failed: {status}")

    try:
        master = _draw_master_artwork(gp, 1024)
        try:
            frames: list[tuple[int, bytes]] = []
            for size in sizes:
                bgra = _downsample_to_bgra(gp, master, size)
                if size <= 48:
                    payload = _bgra_to_ico_dib(bgra, size)
                else:
                    payload = _bgra_to_png(bgra, size, size)
                frames.append((size, payload))

                if preview_png is not None and size == 256:
                    preview_png.parent.mkdir(parents=True, exist_ok=True)
                    preview_png.write_bytes(_bgra_to_png(bgra, size, size))
        finally:
            gp.GdipDisposeImage(master)
    finally:
        gp.GdiplusShutdown(token.value)

    header = struct.pack("<HHH", 0, 1, len(frames))
    directory = bytearray()
    offset = 6 + 16 * len(frames)
    image_blobs = bytearray()
    for size, payload in frames:
        dim = 0 if size >= 256 else size
        directory.extend(
            struct.pack(
                "<BBBBHHII",
                dim,
                dim,
                0,
                0,
                1,
                32,
                len(payload),
                offset,
            )
        )
        image_blobs.extend(payload)
        offset += len(payload)

    output_ico.parent.mkdir(parents=True, exist_ok=True)
    output_ico.write_bytes(header + bytes(directory) + bytes(image_blobs))


if __name__ == "__main__":
    assets_dir = Path(__file__).resolve().parent / "assets"
    ico_path = assets_dir / "scyrox_battery.ico"
    build_ico(ico_path)
    print(f"Generated {ico_path} ({ico_path.stat().st_size} bytes)")
