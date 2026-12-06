#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сборка отдельного FieldMonitor.exe (PyInstaller, один файл).

Запуск:  python build_exe.py
Результат: dist/FieldMonitor.exe (однофайловый, консольный).

Внутри — живой монитор поля/погоды/ветра (track_field.py) через точку входа
field_monitor_exe.py, которая переключает консоль в UTF-8.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

КОРЕНЬ = Path(__file__).resolve().parent

КОМАНДА = [
    sys.executable, "-m", "PyInstaller",
    "--noconfirm", "--clean",
    "--onefile", "--console",
    "--name", "FieldMonitor",
    "--collect-submodules", "pymem",
    "--hidden-import", "pymem.process",
    str(КОРЕНЬ / "field_monitor_exe.py"),
]


def main() -> int:
    print("Сборка:", " ".join(КОМАНДА))
    код = subprocess.call(КОМАНДА, cwd=str(КОРЕНЬ))
    if код == 0:
        exe = КОРЕНЬ / "dist" / "FieldMonitor.exe"
        print(f"Готово: {exe}")
    return код


if __name__ == "__main__":
    raise SystemExit(main())
