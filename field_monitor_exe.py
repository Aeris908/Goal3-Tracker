#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точка входа для собранного FieldMonitor.exe.

Переключает консоль Windows в UTF-8 (иначе русский текст в .exe падает с
UnicodeEncodeError), затем запускает живой монитор поля/погоды/ветра из
track_field.py.
"""

from __future__ import annotations

import ctypes
import sys


def _настроить_консоль() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass
    for поток in (sys.stdout, sys.stderr):
        try:
            поток.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_настроить_консоль()

import track_field  # noqa: E402  (после настройки кодировки)


if __name__ == "__main__":
    raise SystemExit(track_field.main())
