#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точка входа для собранного Goal4Tracker.exe.

Переключает консоль Windows в UTF-8 (иначе русский текст в .exe падает с
UnicodeEncodeError) и передаёт управление единой программе `goal4.py`.
"""

from __future__ import annotations

import ctypes
import os
import sys


def _настроить_консоль() -> None:
    # pythonw.exe has no standard streams. Keep diagnostics available and
    # never let console rendering crash an otherwise working live dashboard.
    if sys.stdout is None or sys.stderr is None:
        from pathlib import Path
        folder = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
        try:
            log = folder / 'export' / 'tracker.log'
            log.parent.mkdir(parents=True, exist_ok=True)
            stream = log.open('a', encoding='utf-8', buffering=1)
        except OSError:
            stream = open(os.devnull, 'w', encoding='utf-8')
        if sys.stdout is None:
            sys.stdout = stream
        if sys.stderr is None:
            sys.stderr = stream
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


def main():
    # Скрываем только собственную консоль двойного клика; терминал пользователя
    # и диагностические режимы остаются доступны.
    if getattr(sys, 'frozen', False) and '--quiet-console' in sys.argv and not any(flag in sys.argv for flag in
            ('--console', '--help', '-h', '--deltas', '--scan', '--netplay', '--no-html')):
        from pathlib import Path
        try:
            processes = (ctypes.c_ulong * 2)()
            if ctypes.windll.kernel32.GetConsoleProcessList(processes, 2) == 1:
                log = Path(sys.executable).parent / 'export' / 'tracker.log'
                log.parent.mkdir(parents=True, exist_ok=True)
                stream = log.open('a', encoding='utf-8', buffering=1)
                sys.stdout = sys.stderr = stream
                ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 0)
        except OSError:
            pass
    try:
        result = goal4.главная()
    except Exception:
        import traceback
        from pathlib import Path
        details = traceback.format_exc()
        folder = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
        crash = folder / 'export' / 'crash.log'
        try:
            crash.parent.mkdir(parents=True, exist_ok=True)
            with crash.open('a', encoding='utf-8') as stream:
                stream.write(details + '\n')
            print(details, file=sys.stderr)
            print(f'Подробности ошибки сохранены: {crash}', file=sys.stderr)
        except OSError:
            print(details, file=sys.stderr)
        result = 1
    return result


if __name__ == "__main__":
    raise SystemExit(main())
