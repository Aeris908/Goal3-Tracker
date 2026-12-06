"""Windowed entry point for Goal 4 Tracker Desktop."""
import sys
from tkinter import messagebox

from goal4_exe import main


if __name__ == '__main__':
    sys.argv.insert(1, '--quiet-console')
    if '--stream' not in sys.argv[1:]:
        sys.argv.insert(1, '--desktop')
    result = main()
    if result:
        messagebox.showerror('Goal 4 Tracker',
                             'Не удалось запустить трекер. Подробности в export/crash.log.')
    raise SystemExit(result)
