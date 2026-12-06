#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Сборка отдельного Goal4TrackerMap.exe, не трогая старые EXE."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

КОРЕНЬ = Path(__file__).resolve().parent
ИМЯ = "Goal4TrackerMap"
РАБОТА = КОРЕНЬ / "build" / "map"
СПЕЦИФИКАЦИЯ = КОРЕНЬ / "build" / "map_spec"
РЕЗУЛЬТАТ = КОРЕНЬ / "dist" / f"{ИМЯ}.exe"


def main() -> int:
    if РЕЗУЛЬТАТ.exists():
        print(f"Уже существует: {РЕЗУЛЬТАТ}. Старые сборки не перезаписываются.")
        return 1
    команда = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--console",
        "--name", ИМЯ,
        "--distpath", str(КОРЕНЬ / "dist"),
        "--workpath", str(РАБОТА),
        "--specpath", str(СПЕЦИФИКАЦИЯ),
        "--collect-submodules", "pymem",
        "--hidden-import", "pymem.process",
        "--hidden-import", "field_detector",
        "--hidden-import", "netplay_players",
        "--hidden-import", "positions",
        "--add-data", f"{КОРЕНЬ / 'frontend'};frontend",
        str(КОРЕНЬ / "goal4_exe.py"),
    ]
    print("Сборка:", " ".join(команда))
    код = subprocess.call(команда, cwd=str(КОРЕНЬ))
    if код == 0:
        print(f"Готово: {РЕЗУЛЬТАТ} ({РЕЗУЛЬТАТ.stat().st_size / 1024 / 1024:.1f} МБ)")
    return код


if __name__ == "__main__":
    raise SystemExit(main())
