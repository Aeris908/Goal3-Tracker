#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Снимок окна эмулятора Mednafen (для разбора миникарты).

Находит главное окно mednafen.exe, снимает его через PrintWindow
(работает и когда окно не в фокусе) и сохраняет PNG.

Запуск:
  python capture_window.py [--out export/screen.png]
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from pathlib import Path

from PIL import Image

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
user32.SetProcessDPIAware()

КОРЕНЬ = Path(__file__).resolve().parent


def найти_окно() -> int | None:
    """Возвращает HWND главного видимого окна процесса mednafen.exe."""
    результат = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def обратный(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        длина = user32.GetWindowTextLengthW(hwnd)
        if длина == 0:
            return True
        буфер = ctypes.create_unicode_buffer(длина + 1)
        user32.GetWindowTextW(hwnd, буфер, длина + 1)
        if "mednafen" in буфер.value.lower() or "goal" in буфер.value.lower():
            r = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            if (r.right - r.left) > 200 and (r.bottom - r.top) > 150:
                результат.append((hwnd, r.right - r.left, r.bottom - r.top))
        return True

    user32.EnumWindows(обратный, 0)
    if not результат:
        return None
    результат.sort(key=lambda x: x[1] * x[2], reverse=True)
    return результат[0][0]


def снять(hwnd: int, путь: Path) -> None:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    ш, в = r.right - r.left, r.bottom - r.top
    hdc_окна = user32.GetWindowDC(hwnd)
    hdc = gdi32.CreateCompatibleDC(hdc_окна)
    bmp = gdi32.CreateCompatibleBitmap(hdc_окна, ш, в)
    gdi32.SelectObject(hdc, bmp)
    # PW_RENDERFULLCONTENT = 2
    user32.PrintWindow(hwnd, hdc, 2)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = ш
    bmi.bmiHeader.biHeight = -в
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = 0
    буфер = ctypes.create_string_buffer(ш * в * 4)
    gdi32.GetDIBits(hdc, bmp, 0, в, буфер, ctypes.byref(bmi), 0)
    img = Image.frombuffer("RGB", (ш, в), буфер, "raw", "BGRX", 0, 1)
    img.save(путь)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(hdc)
    user32.ReleaseDC(hwnd, hdc_окна)


def main() -> int:
    п = argparse.ArgumentParser()
    п.add_argument("--out", type=Path, default=КОРЕНЬ / "export" / "screen.png")
    н = п.parse_args()
    hwnd = найти_окно()
    if hwnd is None:
        print("Окно mednafen.exe не найдено. Запусти эмулятор и игру.")
        return 1
    снять(hwnd, н.out)
    print(f"Снимок сохранён: {н.out} ({н.out.stat().st_size // 1024} КБ)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
