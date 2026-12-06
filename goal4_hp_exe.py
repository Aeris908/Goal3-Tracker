#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точка входа для собранного Goal4TrackerHP.exe.

Это ОТДЕЛЬНЫЙ PoC-билд: та же программа `goal4.py`, но всегда с флагом
`--hp` — в живом дашборде, на live-странице и в отчёте появляется блок HP
игроков в реальном времени ($04E4..$04EF).

Основной `Goal4Tracker.exe` этим не затронут: там HP не показывается.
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

import goal4  # noqa: E402  (после настройки кодировки)


if __name__ == "__main__":
    аргументы = list(sys.argv[1:])
    if "--hp" not in аргументы:
        аргументы.insert(0, "--hp")
    raise SystemExit(goal4.главная(аргументы))
