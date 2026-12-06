#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Калибровка координат: снимок ОЗУ+экрана по нажатию F4.

Запускается в фоне. Каждое нажатие F4 -> export/calib/N.bin + N.png.
Нужно 5 точек с известным положением мяча (или управляемого игрока).
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from pathlib import Path

import pymem
from PIL import Image

КОРЕНЬ = Path(__file__).resolve().parent
КАТАЛОГ = КОРЕНЬ / "export" / "calib"
VK_F4 = 0x73

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
user32.SetProcessDPIAware()


def найти_окно(pid: int):
    окна = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(h):
            r = wintypes.RECT()
            user32.GetWindowRect(h, ctypes.byref(r))
            if r.right - r.left > 200:
                окна.append((h, r.right - r.left, r.bottom - r.top))
        return True

    user32.EnumWindows(cb, 0)
    окна.sort(key=lambda x: x[1] * x[2], reverse=True)
    return окна[0]


class BIH(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BI(ctypes.Structure):
    _fields_ = [("bmiHeader", BIH), ("bmiColors", wintypes.DWORD * 3)]


def снять(h, w, hh, путь: Path) -> None:
    hdcw = user32.GetWindowDC(h)
    hdc = gdi32.CreateCompatibleDC(hdcw)
    bmp = gdi32.CreateCompatibleBitmap(hdcw, w, hh)
    gdi32.SelectObject(hdc, bmp)
    user32.PrintWindow(h, hdc, 2)
    bi = BI()
    bi.bmiHeader.biSize = ctypes.sizeof(BIH)
    bi.bmiHeader.biWidth = w
    bi.bmiHeader.biHeight = -hh
    bi.bmiHeader.biPlanes = 1
    bi.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(w * hh * 4)
    gdi32.GetDIBits(hdc, bmp, 0, hh, buf, ctypes.byref(bi), 0)
    Image.frombuffer("RGB", (w, hh), buf, "raw", "BGRX", 0, 1).save(путь)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(hdc)
    user32.ReleaseDC(h, hdcw)


def main() -> int:
    КАТАЛОГ.mkdir(parents=True, exist_ok=True)
    pm = pymem.Pymem("mednafen.exe")
    h, w, hh = найти_окно(pm.process_id)
    print(f"[калибровка] Окно найдено, жду нажатий F4. Ctrl+C для выхода.", flush=True)
    предыдущее = False
    номер = 0
    конец = time.time() + 300
    while time.time() < конец:
        нажата = bool(user32.GetAsyncKeyState(VK_F4) & 0x8000)
        if нажата and not предыдущее:
            ram = pm.read_bytes(0x012BEA40, 0x2000)
            (КАТАЛОГ / f"{номер}.bin").write_bytes(ram)
            снять(h, w, hh, КАТАЛОГ / f"{номер}.png")
            print(f"[калибровка] снимок {номер} сохранён", flush=True)
            номер += 1
        предыдущее = нажата
        time.sleep(0.02)
    print(f"[калибровка] Готово, снимков: {номер}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
