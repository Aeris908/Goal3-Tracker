#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сборка единого Goal4Tracker.exe (PyInstaller, один файл).

Запуск:  python build_goal4_exe.py
Результат: dist/Goal4Tracker.exe (однофайловый, консольный).

Внутри — вся программа: матч, поле, погода, территория, netplay, точная карта WRAM,
архив матчей и встроенные конфиги pads.json / teams.json
(goal4.py + match_archive.py + run_tracker.py + field_detector.py + netplay_players.py + positions.py).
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
    "--name", "Goal4Tracker",
    "--collect-submodules", "pymem",
    "--hidden-import", "pymem.process",
    "--hidden-import", "field_detector",
    "--hidden-import", "netplay_players",
    "--hidden-import", "positions",
    "--hidden-import", "match_archive",
    "--add-data", f"{КОРЕНЬ / 'pads.json'};.",
    "--add-data", f"{КОРЕНЬ / 'teams.json'};.",
    "--add-data", f"{КОРЕНЬ / 'frontend'};frontend",
    str(КОРЕНЬ / "goal4_exe.py"),
]


def main() -> int:
    desktop = sys.argv[1:] == ['--desktop']
    if sys.argv[1:] and not desktop:
        raise SystemExit('Запуск: python build_goal4_exe.py [--desktop]')
    команда = КОМАНДА.copy()
    каталог = КОРЕНЬ / 'dist'
    имя = 'Goal4Tracker'
    if desktop:
        имя = 'Goal4TrackerDesktop'
        каталог = КОРЕНЬ
        команда[команда.index('--console')] = '--windowed'
        команда[команда.index('--name') + 1] = имя
        команда[-1:] = ['--distpath', str(каталог), '--specpath', str(КОРЕНЬ / 'build'),
                        str(КОРЕНЬ / 'desktop_entry.py')]
    print("Сборка:", " ".join(команда))
    код = subprocess.call(команда, cwd=str(КОРЕНЬ))
    if код == 0:
        exe = каталог / f'{имя}.exe'
        print(f"Готово: {exe} ({exe.stat().st_size / 1024 / 1024:.1f} МБ)")
    return код


if __name__ == "__main__":
    raise SystemExit(main())
