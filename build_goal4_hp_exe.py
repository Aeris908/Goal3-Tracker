#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сборка отдельного PoC-билда с HP: dist/Goal4TrackerHP.exe.

Запуск:  python build_goal4_hp_exe.py
Результат: dist/Goal4TrackerHP.exe (однофайловый, консольный).

Отличие от основного билда только одно: точка входа `goal4_hp_exe.py`
добавляет флаг `--hp`, поэтому в дашборде и отчёте появляется блок HP
игроков в реальном времени. Сам `goal4.py` общий.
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
    "--name", "Goal4TrackerHP",
    "--collect-submodules", "pymem",
    "--hidden-import", "pymem.process",
    "--hidden-import", "field_detector",
    "--hidden-import", "netplay_players",
    "--add-data", f"{КОРЕНЬ / 'frontend'};frontend",
    str(КОРЕНЬ / "goal4_hp_exe.py"),
]


def main() -> int:
    print("Сборка:", " ".join(КОМАНДА))
    код = subprocess.call(КОМАНДА, cwd=str(КОРЕНЬ))
    if код == 0:
        exe = КОРЕНЬ / "dist" / "Goal4TrackerHP.exe"
        print(f"Готово: {exe} ({exe.stat().st_size / 1024 / 1024:.1f} МБ)")
    return код


if __name__ == "__main__":
    raise SystemExit(main())
