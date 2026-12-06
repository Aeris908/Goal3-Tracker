#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Сервис телеметрии и детальной статистики матча Goal 3 NST [T358].nes.

Режимы работы
-------------
``python run_tracker.py --test``
    Первый шаг: запуск эмулятора, перехват консоли, поиск ОЗУ, чтение 64 байт.

``python run_tracker.py --attach [--pid N] --track``
    БОЕВОЙ РЕЖИМ: подключение к УЖЕ ИДУЩЕМУ матчу «в моменте», без запуска
    и без перезапуска эмулятора. Если PID не указан, процесс mednafen.exe
    находится автоматически.

``python run_tracker.py --replay --seconds 600``
    Отладка: проигрывание длинной демки .mcm и покадровая запись телеметрии
    с построением export/phase_map.json и export/calibration.json.

``python run_tracker.py --calibrate --attach --seconds 600``
    Калибровка по живому матчу (тот же сбор телеметрии, но без демки).

Как находится ОЗУ (никаких фиксированных адресов!)
--------------------------------------------------
1. `RAM_LOC` из консоли, если эмулятор запущен нами и сборка его печатает.
2. ОСНОВНОЙ СПОСОБ: COFF-таблица символов файла mednafen.exe, взятая у
   реального запущенного процесса (QueryFullProcessImageNameW). Ищется символ
   `MDFN_IEN_NES::RAM`; его RVA складывается с базой модуля из EnumProcessModules.
   Работает на любой машине, с любым ImageBase/ASLR, в уже идущем матче.
3. Сигнатура включения PowerNES() из docs/nes.cpp (только при нашем запуске):
   8 КБ 0xFF, байты F7/EF/DF по смещениям 8..10 и BF по смещению 15.
4. «Живой отпечаток» из export/calibration.json — набор постоянных байт ОЗУ,
   снятый с демки. Резерв для сборок без таблицы символов.

Найденный адрес всегда проверяется: буфер читается целиком, счёт должен быть
правдоподобным; неизменность содержимого между чтениями лишь предупреждает
(эмулятор может стоять на паузе), но не отбрасывает корректный адрес.

Совместимость: Windows x64, Python 3.10+, pymem. Всё на русском языке.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
from collections import Counter
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# локальный модуль детекции поля/фазы (лежит рядом с этим файлом)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import field_detector as детектор_поля

try:
    import pymem
except ImportError:
    sys.exit("Не найдена библиотека pymem. Установите её: python -m pip install pymem")


# ---------------------------------------------------------------------------
# Пути и константы
# ---------------------------------------------------------------------------

if getattr(sys, "frozen", False):
    # В собранном .exe (PyInstaller) __file__ указывает во временную папку
    # распаковки. Корнем считаем папку самого exe — рядом кладём export/.
    КОРЕНЬ_ПРОЕКТА = Path(sys.executable).resolve().parent
else:
    КОРЕНЬ_ПРОЕКТА = Path(__file__).resolve().parent
ПАПКА_ЭМУЛЯТОРА = КОРЕНЬ_ПРОЕКТА / "Mednafen 0.9.48.C0_doom"
ФАЙЛ_РОМА = КОРЕНЬ_ПРОЕКТА / "rom" / "Goal 3 NST [T358].nes"
ФАЙЛ_ДЕМКИ = (
    ПАПКА_ЭМУЛЯТОРА / "mcm"
    / "Goal 3 NST [T358].a37a0ab0ed1702f5f1ee9cc8ac22da5a.0.mcm"
)
КАТАЛОГ_ВЫГРУЗКИ = КОРЕНЬ_ПРОЕКТА / "export"
ФАЙЛ_ОТЧЁТА = КАТАЛОГ_ВЫГРУЗКИ / "last_match.json"
ФАЙЛ_КАРТЫ_ФАЗ = КАТАЛОГ_ВЫГРУЗКИ / "phase_map.json"
ФАЙЛ_КАЛИБРОВКИ = КАТАЛОГ_ВЫГРУЗКИ / "calibration.json"
ФАЙЛ_ТЕЛЕМЕТРИИ = КАТАЛОГ_ВЫГРУЗКИ / "telemetry.jsonl"
ФАЙЛ_ДИАГНОСТИКИ = КАТАЛОГ_ВЫГРУЗКИ / "ram_discovery.json"
ФАЙЛ_СТОПА = КАТАЛОГ_ВЫГРУЗКИ / "stop.txt"
ФАЙЛ_ДЕЛЬТ_ОЗУ = КАТАЛОГ_ВЫГРУЗКИ / "ram_deltas.jsonl"
ФАЙЛ_КАНДИДАТОВ = КАТАЛОГ_ВЫГРУЗКИ / "ram_map_candidates.json"
ФАЙЛ_КАРТЫ_АДРЕСОВ = КАТАЛОГ_ВЫГРУЗКИ / "address_map.json"
ФАЙЛ_СОБЫТИЙ = КАТАЛОГ_ВЫГРУЗКИ / "events.jsonl"

# Глобальные горячие клавиши для разметки событий вживую (опрос GetAsyncKeyState).
# Выбраны свободные в Mednafen клавиши: порт 2 занят A/D/стрелками/Enter, слоты —
# цифрами, F5/F7/F8 — сейв/лоад/монета. Q/W/E/R/T и F12 эмулятор не использует.
КЛАВИШИ_МЕТОК = {
    0x51: "пас",       # Q
    0x57: "перехват",  # W
    0x45: "удар",      # E
    0x52: "владелец",  # R
    0x54: "гол",       # T (ручная метка, если авто-счёт не поймал)
    0x7B: "конец",     # F12
}

СООТВЕТСТВИЕ_АДРЕСОВ = {
    "счёт_команды_1": "АДРЕС_СЧЁТ_1",
    "счёт_команды_2": "АДРЕС_СЧЁТ_2",
    "владелец_мяча": "АДРЕС_ВЛАДЕЛЕЦ",
    "последнее_касание": "АДРЕС_КАСАНИЕ",
    "статус_мяча": "АДРЕС_СТАТУС_МЯЧА",
    "фаза_1": "АДРЕС_ФАЗА_1",
    "фаза_2": "АДРЕС_ФАЗА_2",
}


def применить_карту_адресов(путь: Path | None) -> None:
    """Позволяет заменить адреса без правки кода: export/address_map.json."""
    if путь is None or not Path(путь).is_file():
        print("[внимание] Карта адресов не задана: используются адреса из брифа, "
              "которые НЕ подтверждены реальной телеметрией")
        return
    данные = json.loads(Path(путь).read_text(encoding="utf-8"))
    for ключ, имя in СООТВЕТСТВИЕ_АДРЕСОВ.items():
        if ключ in данные:
            globals()[имя] = int(данные[ключ], 0)
    print(f"[карта] Адреса загружены из {путь}: "
          f"{json.dumps(данные, ensure_ascii=False)}")


def проанализировать_окно(начало: float, конец: float) -> int:
    """Показывает, какие байты ОЗУ менялись в заданном окне (по ram_deltas.jsonl)."""
    if not ФАЙЛ_ДЕЛЬТ_ОЗУ.is_file():
        print(f"Нет файла дельт: {ФАЙЛ_ДЕЛЬТ_ОЗУ}")
        return 1
    всего_изменений = [0] * РАЗМЕР_ОЗУ
    в_окне: dict[int, list[tuple[float, int, int]]] = {}
    for строка in ФАЙЛ_ДЕЛЬТ_ОЗУ.read_text(encoding="utf-8").splitlines():
        запись = json.loads(строка)
        for ключ, новое in запись["д"].items():
            адрес = int(ключ, 16)
            всего_изменений[адрес] += 1
            if начало <= запись["т"] <= конец:
                в_окне.setdefault(адрес, []).append(
                    (запись["т"], запись.get("старое"), новое)
                )
    print(f"Окно {начало}..{конец} с: изменилось {len(в_окне)} байт")
    приоритет = sorted(
        в_окне, key=lambda а: (всего_изменений[а], а)
    )
    print("Самые «редкие» байты (кандидаты на счёт):")
    for адрес in приоритет[:40]:
        print(f"  ${адрес:04X}: изменений за всю запись {всего_изменений[адрес]:4d}, "
              f"в окне {len(в_окне[адрес])} -> "
              f"{[(round(t, 1), v) for t, _, v in в_окне[адрес][:6]]}")
    return 0

РАЗМЕР_ОЗУ = 0x2000
ЧАСТОТА_ОПРОСА = 60
ПЕРИОД_КАДРА = 1.0 / ЧАСТОТА_ОПРОСА

АДРЕС_СЧЁТ_1 = 0x006B
АДРЕС_СЧЁТ_2 = 0x006C
АДРЕС_ВЛАДЕЛЕЦ = 0x0086
АДРЕС_КАСАНИЕ = 0x003A
АДРЕС_СТАТУС_МЯЧА = 0x0085
АДРЕС_ФАЗА_1 = 0x0010
АДРЕС_ФАЗА_2 = 0x0020
# --- Детекция поля/фазы (подтверждено по матчам, см. field_detector.py) ---
АДРЕС_ФАЗА_ПОЛЯ = 0x005C       # ram_game_script: фаза/состояние поля (ПОЛЕ_*)
АДРЕС_БАНК_ФОНА_ПОЛЯ = 0x05F2  # ram_поле_банк_фона: идентификатор стадиона/поля
АДРЕС_ЦВЕТ_ПОЛЯ = 0x05F4       # ram_цвет_поля
АДРЕС_ПОВЕРХНОСТЬ = 0x05FB     # ram_опция_поверхность_влажность (поверхность+влажность)
АДРЕС_ПОГОДА = 0x0466          # ram_погода_номер_эффекта (0..6)
АДРЕС_ОБЪЁМ_ДОЖДЯ = 0x03AC    # ram_объем_дождя
АДРЕС_СИЛА_ВЕТРА = 0x05FD      # ram_сила_ветра
АДРЕС_СТОРОНА_ВЕТРА = 0x05FE   # ram_сторона_ветра_дождя
АДРЕС_ВЕТЕР_SPD_X_HI = 0x05FF  # ram_ветер_spd_X_hi
АДРЕС_ВЕТЕР_SPD_X_LO = 0x0600  # ram_ветер_spd_X_lo

СЛОТ_ВРАТАРЬ_1, СЛОТ_ВРАТАРЬ_2 = 0, 6
МАКСИМАЛЬНЫЙ_СЧЁТ = 99
ИМЯ_ПРОЦЕССА = "mednafen.exe"

def корректный_bcd(байт: int) -> bool:
    return (байт >> 4) <= 9 and (байт & 0x0F) <= 9


РОЛИ_СЛОТОВ = {
    0: "Вратарь", 1: "Защитник", 2: "Защитник",
    3: "Полузащитник", 4: "Капитан / нападающий 1", 5: "Нападающий 2",
    6: "Вратарь", 7: "Защитник", 8: "Защитник",
    9: "Полузащитник", 10: "Капитан / нападающий 1", 11: "Нападающий 2",
}

ШАБЛОН_RAM_LOC = re.compile(r"RAM_LOC:\s*(0[xX][0-9a-fA-F]+|\d+)", re.IGNORECASE)
СИГНАТУРА_ВКЛЮЧЕНИЯ = bytes(
    [0xFF] * 8 + [0xF7, 0xEF, 0xDF, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]
)
МИНИМУМ_FF_В_БЛОКЕ = 8100

ШАБЛОН_СИМВОЛА_RAM = re.compile(r"MDFN_IEN_NES3RAM(?:E|_E)?$")
СИМВОЛ_РЕЖИМА_ДЕМКИ = "__ZL15ActiveMovieMode"
СИМВОЛ_ТЕКУЩЕЙ_ДЕМКИ = "__ZL12CurrentMovie"

MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
ДОПУСТИМЫЕ_ЗАЩИТЫ = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}
# Эмулятор только 32-битный (PE32), его пространство всегда ниже 2 ГБ.
ВЕРХ_ПРОСТРАНСТВА_32 = 0x7FFF0000

TH32CS_SNAPPROCESS = 0x00000002
WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
VK_SHIFT, VK_F7, VK_OEM_3, VK_RETURN = 0x10, 0x76, 0xC0, 0x0D
WAIT_OBJECT_0, WAIT_TIMEOUT = 0x00000000, 0x00000102


# ---------------------------------------------------------------------------
# Низкоуровневые структуры Windows
# ---------------------------------------------------------------------------

class СведенияОПамяти(ctypes.Structure):
    """MEMORY_BASIC_INFORMATION для VirtualQueryEx."""

    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wintypes.DWORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wintypes.DWORD),
        ("Protect", wintypes.DWORD),
        ("Type", wintypes.DWORD),
    ]


class ЗаписьПроцесса(ctypes.Structure):
    """PROCESSENTRY32W для перебора процессов."""

    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("th32PriorityClass", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


if sys.platform == "win32":
    _ЯДРО = ctypes.WinDLL("kernel32", use_last_error=True)
    _ПОЛЬЗОВАТЕЛЬ = ctypes.WinDLL("user32", use_last_error=True)

    _ЯДРО.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                     ctypes.POINTER(СведенияОПамяти), ctypes.c_size_t]
    _ЯДРО.VirtualQueryEx.restype = ctypes.c_size_t
    _ЯДРО.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _ЯДРО.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _ЯДРО.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ЗаписьПроцесса)]
    _ЯДРО.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ЗаписьПроцесса)]
    _ЯДРО.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    _ЯДРО.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _ЯДРО.WaitForSingleObject.restype = wintypes.DWORD
    _ЯДРО.CloseHandle.argtypes = [wintypes.HANDLE]

    _ТИП_ПЕРЕБОРА_ОКОН = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _ПОЛЬЗОВАТЕЛЬ.EnumWindows.argtypes = [_ТИП_ПЕРЕБОРА_ОКОН, wintypes.LPARAM]
    _ПОЛЬЗОВАТЕЛЬ.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND, ctypes.POINTER(wintypes.DWORD)
    ]
    _ПОЛЬЗОВАТЕЛЬ.PostMessageW.argtypes = [
        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    ]
    _ПОЛЬЗОВАТЕЛЬ.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    _ПОЛЬЗОВАТЕЛЬ.MapVirtualKeyW.restype = wintypes.UINT
else:
    _ЯДРО = None
    _ПОЛЬЗОВАТЕЛЬ = None


def перечислить_процессы() -> list[tuple[int, str]]:
    """Список (PID, имя файла) всех процессов системы."""
    if _ЯДРО is None:
        raise RuntimeError("Перебор процессов доступен только в Windows")
    снимок = _ЯДРО.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not снимок:
        raise RuntimeError("Не удалось создать снимок процессов")
    результат: list[tuple[int, str]] = []
    запись = ЗаписьПроцесса()
    запись.dwSize = ctypes.sizeof(ЗаписьПроцесса)
    try:
        успех = _ЯДРО.Process32FirstW(снимок, ctypes.byref(запись))
        while успех:
            результат.append((запись.th32ProcessID, запись.szExeFile))
            запись.dwSize = ctypes.sizeof(ЗаписьПроцесса)
            успех = _ЯДРО.Process32NextW(снимок, ctypes.byref(запись))
    finally:
        _ЯДРО.CloseHandle(снимок)
    return результат


def пиды_эмулятора() -> list[int]:
    return [
        пид for пид, имя in перечислить_процессы()
        if имя.lower() == ИМЯ_ПРОЦЕССА
    ]


def найти_пид_эмулятора() -> int:
    """Ищет запущенный mednafen.exe; при нескольких процессах берёт последний."""
    кандидаты = пиды_эмулятора()
    if not кандидаты:
        raise RuntimeError("Не найден запущенный процесс mednafen.exe")
    if len(кандидаты) > 1:
        print(f"[внимание] Найдено процессов mednafen.exe: {len(кандидаты)}, "
              f"выбран PID {кандидаты[-1]}. Укажите нужный через --pid.")
    return кандидаты[-1]


def полный_путь_процесса(дескриптор: int) -> Path | None:
    """Возвращает реальный путь exe запущенного процесса."""
    if _ЯДРО is None:
        return None
    буфер = ctypes.create_unicode_buffer(32768)
    размер = wintypes.DWORD(len(буфер))
    успех = _ЯДРО.QueryFullProcessImageNameW(
        wintypes.HANDLE(дескриптор), 0, буфер, ctypes.byref(размер)
    )
    return Path(буфер.value) if успех else None


def перечислить_регионы(дескриптор: int):
    """Генератор (база, размер) доступных зафиксированных областей памяти."""
    if _ЯДРО is None:
        return
    адрес = 0
    while адрес < ВЕРХ_ПРОСТРАНСТВА_32:
        сведения = СведенияОПамяти()
        if not _ЯДРО.VirtualQueryEx(
            wintypes.HANDLE(дескриптор), ctypes.c_void_p(адрес),
            ctypes.byref(сведения), ctypes.sizeof(сведения),
        ):
            break
        база = сведения.BaseAddress or 0
        размер = сведения.RegionSize or 0x1000
        if (
            сведения.State == MEM_COMMIT
            and not (сведения.Protect & PAGE_GUARD)
            and (сведения.Protect & 0xFF) in ДОПУСТИМЫЕ_ЗАЩИТЫ
            and размер >= РАЗМЕР_ОЗУ
        ):
            yield база, размер
        адрес = база + размер
        if размер == 0:
            break


# ---------------------------------------------------------------------------
# Чтение таблицы символов PE-файла
# ---------------------------------------------------------------------------

class ТаблицаСимволов:
    """Читает COFF-таблицу символов mednafen.exe и даёт RVA по имени."""

    def __init__(self, путь: Path):
        self.путь = Path(путь)
        self.символы: dict[str, int] = {}
        self.отпечаток = ""
        self.база_образа = 0
        self._разобрать()

    def _разобрать(self) -> None:
        данные = self.путь.read_bytes()
        self.отпечаток = hashlib.md5(данные).hexdigest()
        смещение_pe = struct.unpack_from("<I", данные, 0x3C)[0]
        if данные[смещение_pe:смещение_pe + 4] != b"PE\x00\x00":
            raise ValueError(f"Не PE-файл: {self.путь}")
        число_секций = struct.unpack_from("<H", данные, смещение_pe + 6)[0]
        размер_заголовка = struct.unpack_from("<H", данные, смещение_pe + 20)[0]
        заголовок = смещение_pe + 24
        self.база_образа = struct.unpack_from("<I", данные, заголовок + 28)[0]

        ва_секций = []
        for номер in range(число_секций):
            сдвиг = заголовок + размер_заголовка + номер * 40
            ва_секций.append(struct.unpack_from("<I", данные, сдвиг + 12)[0])

        указатель = struct.unpack_from("<I", данные, смещение_pe + 12)[0]
        количество = struct.unpack_from("<I", данные, смещение_pe + 16)[0]
        if not указатель or not количество:
            return
        таблица_строк = указатель + количество * 18
        for номер in range(количество):
            сдвиг = указатель + номер * 18
            сырое_имя = данные[сдвиг:сдвиг + 8]
            if сырое_имя[:4] == b"\x00\x00\x00\x00":
                смещение_строки = struct.unpack_from("<I", данные, сдвиг + 4)[0]
                конец = данные.find(b"\x00", таблица_строк + смещение_строки)
                имя = данные[таблица_строк + смещение_строки:конец].decode(
                    "utf-8", errors="replace"
                )
            else:
                имя = сырое_имя.rstrip(b"\x00").decode("utf-8", errors="replace")
            значение = struct.unpack_from("<I", данные, сдвиг + 8)[0]
            секция = struct.unpack_from("<h", данные, сдвиг + 12)[0]
            if 1 <= секция <= len(ва_секций):
                self.символы[имя] = ва_секций[секция - 1] + значение

    def рва(self, точное_имя: str) -> int | None:
        return self.символы.get(точное_имя)

    def рва_озу(self) -> int | None:
        """Ищет символ MDFN_IEN_NES::RAM по шаблону, либо точное имя."""
        for точное in ("__ZN12MDFN_IEN_NES3RAME", "_ZN12MDFN_IEN_NES3RAME"):
            if точное in self.символы:
                return self.символы[точное]
        for имя, значение in self.символы.items():
            if ШАБЛОН_СИМВОЛА_RAM.search(имя):
                return значение
        return None

    def рва_режима_демки(self) -> int | None:
        return self.символы.get(СИМВОЛ_РЕЖИМА_ДЕМКИ)

    def рва_текущей_демки(self) -> int | None:
        return self.символы.get(СИМВОЛ_ТЕКУЩЕЙ_ДЕМКИ)


# ---------------------------------------------------------------------------
# Подача горячих клавиш в окно эмулятора (только для отладочной демки)
# ---------------------------------------------------------------------------

class КлавиатураОкна:
    """Отправляет WM_KEYDOWN/WM_KEYUP напрямую в окно, без захвата фокуса."""

    def __init__(self, пид: int):
        self.пид = пид

    def окна(self) -> list[int]:
        if _ПОЛЬЗОВАТЕЛЬ is None:
            return []
        найденные: list[int] = []

        def обработать(дескриптор, _):
            идентификатор = wintypes.DWORD()
            _ПОЛЬЗОВАТЕЛЬ.GetWindowThreadProcessId(
                дескриптор, ctypes.byref(идентификатор)
            )
            if идентификатор.value == self.пид and _ПОЛЬЗОВАТЕЛЬ.IsWindowVisible(дескриптор):
                найденные.append(дескриптор)
            return True

        _ПОЛЬЗОВАТЕЛЬ.EnumWindows(_ТИП_ПЕРЕБОРА_ОКОН(обработать), 0)
        return найденные

    def ждать_окно(self, таймаут: float = 20.0) -> int | None:
        """SDL создаёт окно не сразу — ждём его до подачи клавиш."""
        срок = time.monotonic() + таймаут
        while time.monotonic() < срок:
            окна = self.окна()
            if окна:
                print(f"[демка] Окно эмулятора найдено: 0x{окна[0]:x}")
                return окна[0]
            time.sleep(0.25)
        return None

    @staticmethod
    def _событие(окно: int, код: int, вниз: bool) -> None:
        сканкод = _ПОЛЬЗОВАТЕЛЬ.MapVirtualKeyW(код, 0)
        параметр = (сканкод << 16) | 1
        if not вниз:
            параметр |= (1 << 30) | (1 << 31)
        _ПОЛЬЗОВАТЕЛЬ.PostMessageW(
            окно, WM_KEYDOWN if вниз else WM_KEYUP, код, параметр
        )

    def нажать(self, код: int, с_шифтом: bool = False) -> bool:
        окна = self.окна()
        if not окна:
            return False
        окно = окна[0]
        if с_шифтом:
            self._событие(окно, VK_SHIFT, True)
            time.sleep(0.04)
        self._событие(окно, код, True)
        time.sleep(0.08)
        self._событие(окно, код, False)
        if с_шифтом:
            time.sleep(0.04)
            self._событие(окно, VK_SHIFT, False)
        time.sleep(0.45)
        return True

    def удерживать(self, код: int) -> bool:
        окна = self.окна()
        if not окна:
            return False
        self._событие(окна[0], код, True)
        return True

    def отпустить(self, код: int) -> bool:
        окна = self.окна()
        if не_найдено(окна):
            return False
        self._событие(окна[0], код, False)
        return True


def не_найдено(окна: list[int]) -> bool:
    """Проверка, что список окон пуст."""
    return not окна


# ---------------------------------------------------------------------------
# Поиск буфера ОЗУ
# ---------------------------------------------------------------------------

class ОбнаружительОЗУ:
    """Находит $0000 в процессе эмулятора без привязки к адресу машины."""

    def __init__(self, подключение: "Подключение"):
        self.подключение = подключение
        self.память = подключение.память
        self.таблица: ТаблицаСимволов | None = None
        self.база_модуля: int | None = None
        self.размер_модуля: int | None = None
        self.путь_exe: Path | None = None
        self._подготовить()

    def _подготовить(self) -> None:
        # Берём путь exe именно у запущенного процесса, а не из нашей папки.
        self.путь_exe = полный_путь_процесса(self.память.process_handle)
        if self.путь_exe is None or not self.путь_exe.is_file():
            self.путь_exe = self.подключение.файл_эмулятора
        if self.путь_exe.is_file():
            try:
                self.таблица = ТаблицаСимволов(self.путь_exe)
            except Exception as ошибка:
                print(f"[поиск] Не удалось разобрать PE: {ошибка}")
        искомое = self.путь_exe.name.lower() if self.путь_exe else ИМЯ_ПРОЦЕССА
        try:
            for модуль in self.память.list_modules():
                имя = str(модуль.name).lower()
                if имя.endswith(искомое) or имя.endswith(ИМЯ_ПРОЦЕССА):
                    self.база_модуля = модуль.lpBaseOfDll
                    self.размер_модуля = модуль.SizeOfImage
                    break
        except Exception as ошибка:
            print(f"[поиск] Не удалось перечислить модули: {ошибка}")
        if self.база_модуля is None and self.таблица:
            self.база_модуля = self.таблица.база_образа

    def адрес_из_символов(self) -> int | None:
        if self.таблица is None or self.база_модуля is None:
            return None
        рва = self.таблица.рва_озу()
        if рва is None:
            return None
        if self.размер_модуля and рва >= self.размер_модуля:
            return None
        return self.база_модуля + рва

    def адрес_по_сигнатуре_включения(self) -> int | None:
        for база, размер in перечислить_регионы(self.память.process_handle):
            смещение = 0
            while смещение < размер:
                длина = min(размер - смещение, 4 * 1024 * 1024)
                try:
                    данные = self.память.read_bytes(база + смещение, длина)
                except Exception:
                    смещение += длина
                    continue
                позиция = 0
                while True:
                    индекс = данные.find(СИГНАТУРА_ВКЛЮЧЕНИЯ, позиция)
                    if индекс < 0:
                        break
                    кандидат = база + смещение + индекс
                    позиция = индекс + 1
                    try:
                        блок = self.память.read_bytes(кандидат, РАЗМЕР_ОЗУ)
                    except Exception:
                        continue
                    if len(блок) == РАЗМЕР_ОЗУ and блок.count(0xFF) >= МИНИМУМ_FF_В_БЛОКЕ:
                        return кандидат
                смещение += длина
        return None

    def адрес_по_отпечатку(self) -> int | None:
        """Резерв: ищем буфер по постоянным байтам из calibration.json."""
        if not ФАЙЛ_КАЛИБРОВКИ.is_file():
            return None
        try:
            данные = json.loads(ФАЙЛ_КАЛИБРОВКИ.read_text(encoding="utf-8"))
            отпечаток = данные.get("отпечаток_озу", [])
        except Exception:
            return None
        if len(отпечаток) < 6:
            return None
        пары = [(int(запись["смещение"], 0), int(запись["значение"], 0))
                for запись in отпечаток]
        первый_офсет, первое_значение = пары[0]
        for база, размер in перечислить_регионы(self.память.process_handle):
            смещение = 0
            while смещение < размер:
                длина = min(размер - смещение, 4 * 1024 * 1024)
                try:
                    блок = self.память.read_bytes(база + смещение, длина)
                except Exception:
                    смещение += длина
                    continue
                позиция = 0
                while True:
                    индекс = блок.find(bytes([первое_значение]), позиция)
                    if индекс < 0:
                        break
                    позиция = индекс + 1
                    начало = индекс - первый_офсет
                    if начало < 0 or начало + РАЗМЕР_ОЗУ > len(блок):
                        continue
                    if all(блок[начало + офсет] == значение for офсет, значение in пары):
                        адрес = база + смещение + начало
                        if self.проверить(адрес, проверять_динамику=False):
                            return адрес
                смещение += длина
        return None

    def проверить(self, адрес: int | None, проверять_динамику: bool = True) -> bool:
        """Проверяет, что по адресу действительно ОЗУ NES, а не случайный буфер."""
        if адрес is None or адрес <= 0:
            return False
        try:
            блок = self.память.read_bytes(адрес, РАЗМЕР_ОЗУ)
        except Exception:
            return False
        if len(блок) != РАЗМЕР_ОЗУ:
            return False
        адреса_bcd = getattr(self.подключение, 'адреса_счёта_bcd', None)
        if адреса_bcd is None:
            if any(МАКСИМАЛЬНЫЙ_СЧЁТ < блок[адрес] < 0xFF for адрес in (АДРЕС_СЧЁТ_1, АДРЕС_СЧЁТ_2)):
                return False
        elif any(блок[адрес] != 0xFF and not корректный_bcd(блок[адрес])
                 for адрес in адреса_bcd):
            return False
        if проверять_динамику:
            time.sleep(0.20)
            try:
                снова = self.память.read_bytes(адрес, 128)
            except Exception:
                return False
            if снова == блок[:128]:
                print("[поиск] Содержимое не меняется (возможно, эмулятор на паузе)")
        return True

    def найти(self, адрес_из_консоли: int | None = None,
              адрес_из_сканера: int | None = None) -> tuple[int, str]:
        """Приоритет: RAM_LOC -> PE-символ -> сигнатура включения -> отпечаток."""
        цепочка: list[tuple[str, int | None]] = [
            ("RAM_LOC из консоли", адрес_из_консоли),
            ("символ PE + база модуля", self.адрес_из_символов()),
            ("сигнатура PowerNES()", адрес_из_сканера),
            ("живой отпечаток из calibration.json", None),
        ]
        for источник, адрес in цепочка:
            if источник.startswith("живой отпечаток"):
                адрес = self.адрес_по_отпечатку()
            if адрес is None:
                continue
            if self.проверить(адрес):
                return адрес, источник
            print(f"[поиск] Кандидат из «{источник}» ({адрес:#010x}) не прошёл проверку")
        raise RuntimeError(
            "Не удалось найти ОЗУ: ни RAM_LOC, ни PE-символ, ни сигнатура "
            "включения, ни отпечаток из калибровки не дали живого буфера"
        )

    def диагностика(self) -> dict:
        рва = self.таблица.рва_озу() if self.таблица else None
        return {
            "путь_exe": str(self.путь_exe) if self.путь_exe else None,
            "md5_exe": self.таблица.отпечаток if self.таблица else None,
            "база_модуля": f"0x{self.база_модуля:08x}" if self.база_модуля else None,
            "размер_модуля": self.размер_модуля,
            "рва_символа_ram": f"0x{рва:08x}" if рва is not None else None,
            "символов_в_таблице": len(self.таблица.символы) if self.таблица else 0,
        }


# ---------------------------------------------------------------------------
# Подключение к эмулятору: запуск ИЛИ присоединение к живому матчу
# ---------------------------------------------------------------------------

class Подключение:
    """Владеет процессом, консолью (если запускали сами) и адресом ОЗУ."""

    def __init__(self, папка_эмулятора: Path = ПАПКА_ЭМУЛЯТОРА,
                 файл_рома: Path = ФАЙЛ_РОМА, таймаут: float = 20.0):
        self.папка_эмулятора = Path(папка_эмулятора)
        self.файл_эмулятора = self.папка_эмулятора / "mednafen.exe"
        self.файл_рома = Path(файл_рома)
        self.таймаут = таймаут
        self.процесс: subprocess.Popen | None = None
        self.пид: int | None = None
        self.память: "pymem.Pymem | None" = None
        self.база: int | None = None
        self.источник_адреса = ""
        self.строки_консоли: list[str] = []
        self.мы_запустили = False
        self.обнаружитель: ОбнаружительОЗУ | None = None
        self._адрес_из_консоли: int | None = None
        self._адрес_из_сканера: int | None = None
        self._остановка = threading.Event()
        self.отмена_поиска = lambda: False
        self._время_запуска = 0.0
        self._размер_журнала = 0

    def запустить(self, дополнительные_ключи: list[str] | None = None) -> None:
        if not self.файл_эмулятора.is_file():
            raise FileNotFoundError(f"Не найден эмулятор: {self.файл_эмулятора}")
        if not self.файл_рома.is_file():
            raise FileNotFoundError(f"Не найден ROM: {self.файл_рома}")
        окружение = os.environ.copy()
        окружение["SDL_STDIO_REDIRECT"] = "0"   # иначе stdout уйдёт в stdout.txt
        окружение["MEDNAFEN_HOME"] = str(self.папка_эмулятора)  # локальный конфиг
        команда = [str(self.файл_эмулятора)]
        команда.extend(дополнительные_ключи or [])
        команда.append(str(self.файл_рома))
        print("[запуск] Команда:", " | ".join(команда))
        print("[запуск] Рабочая папка:", self.папка_эмулятора)
        self._время_запуска = time.time()
        журнал = self.папка_эмулятора / "stdout.txt"
        self._размер_журнала = журнал.stat().st_size if журнал.exists() else 0
        self.процесс = subprocess.Popen(
            команда, cwd=str(self.папка_эмулятора),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            bufsize=0, env=окружение,
        )
        self.мы_запустили = True
        self.пид = self.процесс.pid
        print(f"[запуск] PID эмулятора: {self.процесс.pid}")
        self.память = pymem.Pymem(self.процесс.pid)
        threading.Thread(target=self._читать_консоль, daemon=True).start()

    def подключиться(self, пид: int | None = None,
                     ждать: bool = False, таймаут_ожидания: float = 0) -> None:
        if пид is None:
            if ждать and таймаут_ожидания <= 0:
                таймаут_ожидания = 3600.0
            срок = time.monotonic() + (таймаут_ожидания if ждать else 0)
            секунд_ожидания = 0
            while True:
                try:
                    пид = найти_пид_эмулятора()
                    break
                except RuntimeError:
                    if not ждать or time.monotonic() >= срок:
                        raise
                    if секунд_ожидания % 10 == 0:
                        print(f"[подключение] Жду запуск mednafen.exe ... "
                              f"{секунд_ожидания} с")
                    секунд_ожидания += 1
                    time.sleep(1.0)
        self.процесс = None
        self.мы_запустили = False
        self.память = pymem.Pymem(int(пид))
        self.пид = int(пид)
        print(f"[подключение] Присоединились к PID {пид} (эмулятор не перезапускаем)")
        print(f"[подключение] Дескриптор процесса: {self.память.process_handle}")
        путь = полный_путь_процесса(self.память.process_handle)
        if путь:
            print(f"[подключение] Исполняемый файл процесса: {путь}")

    def _читать_консоль(self) -> None:
        assert self.процесс is not None and self.процесс.stdout is not None
        for сырая in iter(self.процесс.stdout.readline, b""):
            строка = сырая.decode("utf-8", errors="replace").rstrip("\r\n")
            self.строки_консоли.append(строка)
            совпадение = ШАБЛОН_RAM_LOC.search(строка)
            if совпадение:
                self._адрес_из_консоли = int(совпадение.group(1), 0)

    def _адрес_из_файла_журнала(self) -> int | None:
        журнал = self.папка_эмулятора / "stdout.txt"
        try:
            if not журнал.exists() or журнал.stat().st_mtime < self._время_запуска:
                return None
            if журнал.stat().st_size == self._размер_журнала:
                return None
            self._размер_журнала = журнал.stat().st_size
            текст = журнал.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        совпадение = ШАБЛОН_RAM_LOC.search(текст)
        return int(совпадение.group(1), 0) if совпадение else None

    def _сканировать_включение(self) -> None:
        while not self._остановка.is_set() and self._адрес_из_сканера is None:
            if self.обнаружитель is None:
                time.sleep(0.05)
                continue
            try:
                адрес = self.обнаружитель.адрес_по_сигнатуре_включения()
            except Exception:
                адрес = None
            if адрес is not None:
                self._адрес_из_сканера = адрес
                return
            time.sleep(0.05)

    def дождаться_базы(self) -> int:
        if self.память is None:
            raise RuntimeError("Нет подключения к процессу")
        self.обнаружитель = ОбнаружительОЗУ(self)
        диагностика = self.обнаружитель.диагностика()
        print("[поиск] Диагностика PE:", json.dumps(диагностика, ensure_ascii=False))
        if диагностика["рва_символа_ram"]:
            print("[поиск] Адрес вычислен из символа PE и базы модуля этого "
                  "процесса — привязки к конкретной машине нет")
        if self.мы_запустили:
            threading.Thread(target=self._сканировать_включение, daemon=True).start()

        срок = time.monotonic() + self.таймаут
        последняя_причина = ""
        while time.monotonic() < срок:
            if self._остановка.is_set() or self.отмена_поиска() or not self.процесс_жив():
                break
            if self._адрес_из_консоли is None and self.мы_запустили:
                адрес_журнала = self._адрес_из_файла_журнала()
                if адрес_журнала is not None:
                    self._адрес_из_консоли = адрес_журнала
            try:
                self.база, self.источник_адреса = self.обнаружитель.найти(
                    self._адрес_из_консоли, self._адрес_из_сканера
                )
                break
            except RuntimeError as ошибка:
                последняя_причина = str(ошибка)
            if not self.процесс_жив():
                break
            self._остановка.wait(0.10)
        self._остановка.set()
        if self.база is None:
            raise RuntimeError(последняя_причина or "Не удалось найти ОЗУ")
        print(f"[память] Базовый адрес $0000 = 0x{self.база:08x}")
        print(f"[память] Источник адреса: {self.источник_адреса}")
        self._сохранить_диагностику()
        return self.база

    def _сохранить_диагностику(self) -> None:
        try:
            КАТАЛОГ_ВЫГРУЗКИ.mkdir(parents=True, exist_ok=True)
            данные = {
                "время": datetime.now().isoformat(timespec="seconds"),
                "адрес_в_этом_процессе": f"0x{self.база:08x}",
                "источник": self.источник_адреса,
                "примечание": "Адрес вычисляется заново в каждом процессе, "
                              "переносить его на другую машину нельзя",
                **(self.обнаружитель.диагностика() if self.обнаружитель else {}),
            }
            ФАЙЛ_ДИАГНОСТИКИ.write_text(
                json.dumps(данные, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass

    def прочитать(self, смещение: int, длина: int = 1) -> bytes:
        if self.база is None:
            raise RuntimeError("Адрес ОЗУ ещё не найден")
        return self.память.read_bytes(self.база + смещение, длина)

    def прочитать_кадр(self) -> bytes:
        # A transient partial ReadProcessMemory call need not end a match.
        for попытка in range(2):
            try:
                кадр = self.прочитать(0, РАЗМЕР_ОЗУ)
                if len(кадр) == РАЗМЕР_ОЗУ:
                    return кадр
            except pymem.exception.MemoryReadError:
                if попытка:
                    raise
        raise RuntimeError(f"Неполное чтение ОЗУ: ожидалось {РАЗМЕР_ОЗУ} байт")

    def прочитать_wram(self) -> bytes:
        """Читает $6000..$7FFF только при подтверждённом живом отображении WRAM."""
        if self.память is None:
            raise RuntimeError("Нет подключения к процессу для чтения WRAM")
        обнаружитель = self.обнаружитель
        if обнаружитель is None:
            raise RuntimeError("Нет обнаружителя ОЗУ для чтения WRAM")
        таблица = обнаружитель.таблица
        if таблица is None or таблица.отпечаток != "39bcb622bdfd0c67358546759b74c1f8":
            raise RuntimeError("Неизвестная сборка EXE: чтение WRAM не поддерживается")

        рва_wram, размер_wram = 0x0101F080, 0x2000
        рва_размера, рва_aread, рва_обработчика = 0x0101D060, 0x00F00E60, 0x00133030
        база = обнаружитель.база_модуля
        размер_модуля = обнаружитель.размер_модуля
        # Размер отсутствует при fallback к ImageBase: такая база недостоверна.
        if (not isinstance(база, int) or база <= 0
                or not isinstance(размер_модуля, int)
                or размер_модуля < рва_wram + размер_wram
                or база + размер_модуля > 0x100000000):
            raise RuntimeError("Нет достоверной базы и размера модуля для чтения WRAM")

        def прочитать_точно(рва: int, длина: int) -> bytes:
            try:
                данные = self.память.read_bytes(база + рва, длина)
            except Exception as ошибка:
                raise RuntimeError(
                    f"Ошибка чтения WRAM по адресу {база + рва:#010x}: {ошибка}"
                ) from ошибка
            if len(данные) != длина:
                raise RuntimeError(
                    f"Неполное чтение WRAM по адресу {база + рва:#010x}: "
                    f"получено {len(данные)} из {длина} байт"
                )
            return данные

        размер = struct.unpack("<I", прочитать_точно(рва_размера, 4))[0]
        if размер != размер_wram:
            raise RuntimeError(f"Неверный размер WRAMSize: {размер}, ожидалось 8192")
        for адрес_cpu in (0x7880, 0x799F):
            указатель = struct.unpack(
                "<I", прочитать_точно(рва_aread + 4 * адрес_cpu, 4)
            )[0]
            if указатель != база + рва_обработчика:
                raise RuntimeError(
                    f"Несовпадающий обработчик ARead для ${адрес_cpu:04X}: "
                    f"{указатель:#010x} вместо MAWRAM"
                )
        код = (b"\x0f\xb6\x81"
               + struct.pack("<I", база + рва_wram - 0x6000) + b"\xc3")
        if прочитать_точно(рва_обработчика, len(код)) != код:
            raise RuntimeError("Несовпадающий код обработчика MAWRAM или адрес WRAM")
        return прочитать_точно(рва_wram, размер_wram)

    def процесс_жив(self) -> bool:
        if self.процесс is not None:
            return self.процесс.poll() is None
        if self.память is None or _ЯДРО is None:
            return False
        состояние = _ЯДРО.WaitForSingleObject(
            wintypes.HANDLE(self.память.process_handle), 0
        )
        return состояние == WAIT_TIMEOUT

    def вывести_консоль(self, максимум: int = 100) -> None:
        print("\n=== ВЫВОД КОНСОЛИ ЭМУЛЯТОРА ===")
        for строка in self.строки_консоли[:максимум]:
            print("[эмулятор]", строка)
        всего = len(self.строки_консоли)
        if всего > максимум:
            print(f"[эмулятор] ... и ещё {всего - максимум} строк")
        print(f"=== ВСЕГО СТРОК: {всего} ===")
        совпадения = [с for с in self.строки_консоли if ШАБЛОН_RAM_LOC.search(с)]
        print("Строк с RAM_LOC в консоли:", len(совпадения))
        for строка in совпадения:
            print("[RAM_LOC]", строка)

    def остановить(self) -> None:
        self._остановка.set()
        if self.мы_запустили and self.процесс is not None and self.процесс.poll() is None:
            self.процесс.terminate()
            try:
                self.процесс.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.процесс.kill()
            print("[запуск] Эмулятор остановлен")
        if self.память is not None and self.память.process_handle:
            self.память.close_process()
        self.память = None


# ---------------------------------------------------------------------------
# Первый шаг: проверка связи
# ---------------------------------------------------------------------------

def распечатать_дамп(данные: bytes, заголовок: str) -> None:
    print(f"\n{заголовок}")
    for строка in range(0, len(данные), 16):
        часть = данные[строка:строка + 16]
        print(f"  ${строка:04X}: " + " ".join(f"{байт:02X}" for байт in часть))


def выполнить_тест(подключение: Подключение, строк_консоли: int = 100) -> None:
    print("=== ПЕРВЫЙ ШАГ: ПРОВЕРКА СВЯЗИ ===")
    # Процесс уже запущен (или к нему уже подключились) в главной().
    первые_64 = подключение.прочитать(0, 64)
    распечатать_дамп(первые_64, "--- ПЕРВЫЕ 64 БАЙТА $0000-$003F (момент подключения) ---")
    print("\n[тест] Ожидание 2 секунды игрового времени...")
    time.sleep(2.0)
    живые_64 = подключение.прочитать(0, 64)
    распечатать_дамп(живые_64, "--- ПЕРВЫЕ 64 БАЙТА $0000-$003F (через 2 секунды) ---")
    print("[тест] Буфер изменился:", живые_64 != первые_64)
    print("\n--- КОНТРОЛЬНЫЕ АДРЕСА МАТЧА ---")
    for название, адрес in [
        ("Счёт команды 1", АДРЕС_СЧЁТ_1), ("Счёт команды 2", АДРЕС_СЧЁТ_2),
        ("Владелец мяча $0086", АДРЕС_ВЛАДЕЛЕЦ),
        ("Последнее касание $003A", АДРЕС_КАСАНИЕ),
        ("Статус мяча $0085", АДРЕС_СТАТУС_МЯЧА),
        ("Фаза $0010", АДРЕС_ФАЗА_1), ("Фаза $0020", АДРЕС_ФАЗА_2),
    ]:
        значение = подключение.прочитать(адрес)[0]
        print(f"  {название}: {значение:3d} (0x{значение:02X})")
    подключение.вывести_консоль(строк_консоли)
    print("\n=== ПРОВЕРКА СВЯЗИ ЗАВЕРШЕНА ===")


# ---------------------------------------------------------------------------
# Калибровка: покадровая телеметрия с демки или с живого матча
# ---------------------------------------------------------------------------

class Калибровщик:
    """Собирает телеметрию и строит карту фаз, коды статусов и отпечаток ОЗУ."""

    def __init__(self, подключение: Подключение, каталог: Path = КАТАЛОГ_ВЫГРУЗКИ):
        self.подключение = подключение
        self.каталог = Path(каталог)
        self.записи: list[dict] = []
        self.инварианты: dict[int, int] | None = None
        self.номер_кадра = 0

    def _заметить_отпечаток(self, кадр: bytes) -> None:
        if self.инварианты is None:
            self.инварианты = {позиция: кадр[позиция] for позиция in range(0x100)}
            return
        for позиция in list(self.инварианты):
            if self.инварианты[позиция] != кадр[позиция]:
                del self.инварианты[позиция]

    def собрать(self, секунд: float, частота: int = 120,
                интервал_прогресса: float = 2.0,
                файл_стопа: Path | None = ФАЙЛ_СТОПА) -> None:
        """Пишет telemetry.jsonl инкрементно: сессию можно прервать в любой момент."""
        self.каталог.mkdir(parents=True, exist_ok=True)
        период = 1.0 / частота
        начало = time.perf_counter()
        следующий = начало
        последний_отчёт = начало
        print(f"[калибровка] Сбор {секунд:.0f} с, частота {частота} Гц, файл {ФАЙЛ_ТЕЛЕМЕТРИИ}")
        with ФАЙЛ_ТЕЛЕМЕТРИИ.open("w", encoding="utf-8") as файл:
            try:
                while time.perf_counter() - начало < секунд:
                    if файл_стопа is not None and Path(файл_стопа).exists():
                        print("[калибровка] Получен сигнал остановки, сохраняем результат")
                        break
                    if not self.подключение.процесс_жив():
                        print("[калибровка] Эмулятор завершился")
                        break
                    try:
                        кадр = self.подключение.прочитать_кадр()
                    except Exception as ошибка:
                        print(f"[калибровка] Ошибка чтения: {ошибка}")
                        break
                    if len(кадр) != РАЗМЕР_ОЗУ:
                        continue
                    self.номер_кадра += 1
                    прошло = time.perf_counter() - начало
                    запись = {
                        "к": self.номер_кадра,
                        "т": round(прошло, 3),
                        "с1": кадр[АДРЕС_СЧЁТ_1],
                        "с2": кадр[АДРЕС_СЧЁТ_2],
                        "ф1": кадр[АДРЕС_ФАЗА_1],
                        "ф2": кадр[АДРЕС_ФАЗА_2],
                        "ст": кадр[АДРЕС_СТАТУС_МЯЧА],
                        "вл": кадр[АДРЕС_ВЛАДЕЛЕЦ],
                        "кас": кадр[АДРЕС_КАСАНИЕ],
                    }
                    файл.write(json.dumps(запись, ensure_ascii=False) + "\n")
                    self.записи.append(запись)
                    if self.номер_кадра % 60 == 0:
                        self._заметить_отпечаток(кадр)
                    if time.perf_counter() - последний_отчёт >= интервал_прогресса:
                        последний_отчёт = time.perf_counter()
                        print(f"[чтение] {прошло:7.1f} с | счёт {запись['с1']:2d}:{запись['с2']:<2d} "
                              f"| фаза {запись['ф1']:02X}:{запись['ф2']:02X} "
                              f"| мяч {запись['ст']:3d} | владелец {запись['вл']:3d} "
                              f"| касание {запись['кас']:3d} | кадров {self.номер_кадра}")
                        файл.flush()
                    следующий += период
                    пауза = следующий - time.perf_counter()
                    if пауза > 0:
                        time.sleep(пауза)
                    else:
                        следующий = time.perf_counter()
            except KeyboardInterrupt:
                print("\n[калибровка] Остановка по Ctrl+C, анализируем накопленное")
        print(f"[калибровка] Собрано кадров: {self.номер_кадра}")
        self.проанализировать()

    @staticmethod
    def _ключ(запись: dict) -> str:
        return f"{запись['ф1']:02X}:{запись['ф2']:02X}"

    def проанализировать(self) -> None:
        if not self.записи:
            print("[калибровка] Нет данных для анализа")
            return
        голы: list[int] = []
        предыдущий = None
        for индекс, запись in enumerate(self.записи):
            счёт = (запись["с1"], запись["с2"])
            if счёт[0] > 99 or счёт[1] > 99:
                continue
            if предыдущий and (счёт[0] > предыдущий[0] or счёт[1] > предыдущий[1]):
                голы.append(индекс)
            предыдущий = счёт

        фазы = Counter(self._ключ(з) for з in self.записи)
        статусы = Counter(з["ст"] for з in self.записи)
        владельцы = Counter(з["вл"] for з in self.записи)
        активные = [з for з in self.записи if 0 <= з["вл"] <= 11 and з["с1"] <= 99]
        фазы_активные = Counter(self._ключ(з) for з in активные)
        код_матча = (
            фазы_активные.most_common(1)[0][0] if фазы_активные
            else фазы.most_common(1)[0][0]
        )

        коды_возле_голов: Counter = Counter()
        for индекс in голы:
            от = max(0, индекс - 120)
            до = min(len(self.записи), индекс + 360)
            for запись in self.записи[от:до]:
                коды_возле_голов[self._ключ(запись)] += 1
        заставка = [
            код for код in коды_возле_голов
            if код != код_матча and фазы[код] < 0.25 * len(self.записи)
        ]

        перерыв, конец = [], []
        сегменты = []
        текущий_код = self._ключ(self.записи[0])
        старт = 0
        for индекс in range(1, len(self.записи)):
            код = self._ключ(self.записи[индекс])
            if код != текущий_код:
                if индекс - старт >= 300 and текущий_код != код_матча:
                    сегменты.append((старт, индекс, текущий_код))
                старт, текущий_код = индекс, код
        if len(self.записи) - старт >= 300 and текущий_код != код_матча:
            сегменты.append((старт, len(self.записи), текущий_код))
        for старт, финиш, код in сегменты:
            if финиш >= len(self.записи) - 120:
                конец.append(код)
            elif старт > len(self.записи) * 0.15:
                перерыв.append(код)

        # Если за всю сессию не было ни голов, ни смены фазы, карта недостоверна:
        # не даём трекеру отфильтровать реальный матч по менюшному коду.
        # Признак настоящей игры: мяч переходил между несколькими игроками.
        # В меню владелец и статус постоянны, такая карта нам не нужна.
        пригодна = bool(голы) or (len(владельцы) >= 3 and len(фазы) >= 2)
        карта = {
            "пригодна": пригодна,
            "матч": sorted({код_матча}) if пригодна else [],
            "перерыв": sorted(set(перерыв)),
            "конец": sorted(set(конец)),
            "заставка_гола": sorted(set(заставка)),
            "_комментарий": "Ключи вида AA:BB = значения $0010:$0020 в HEX",
            "_предупреждение": (
                "" if пригодна else
                "В сессии не было голов и смены фаз (меню/пауза). "
                "Карта не используется трекером, нужна запись реального матча."
            ),
        }
        ФАЙЛ_КАРТЫ_ФАЗ.write_text(
            json.dumps(карта, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        отпечаток = []
        if пригодна:
            for позиция in sorted(self.инварианты or {}):
                значение = self.инварианты[позиция]
                if значение not in (0x00, 0xFF) and len(отпечаток) < 24:
                    отпечаток.append({"смещение": hex(позиция), "значение": hex(значение)})

        калибровка = {
            "время": datetime.now().isoformat(timespec="seconds"),
            "источник": "демка .mcm" if self.подключение.мы_запустили else "живой матч",
            "кадров": self.номер_кадра,
            "голов_зафиксировано": len(голы),
            "номера_кадров_голов": голы[:100],
            "коды_фазы": dict(фазы.most_common()),
            "коды_статуса_мяча": {str(к): ч for к, ч in статусы.most_common()},
            "коды_владельца": {str(к): ч for к, ч in владельцы.most_common()},
            "отпечаток_озу": отпечаток,
            "статус_калибровки": (
                "полная" if голы and (перерыв or конец) else
                "частичная: мало событий, карту фаз можно дополнить вручную"
            ),
        }
        ФАЙЛ_КАЛИБРОВКИ.write_text(
            json.dumps(калибровка, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print("[калибровка] Карта фаз:", json.dumps(карта, ensure_ascii=False))
        print(f"[калибровка] Голов: {len(голы)}, постоянных байт для отпечатка: {len(отпечаток)}")
        print(f"[калибровка] Записано: {ФАЙЛ_КАРТЫ_ФАЗ}, {ФАЙЛ_КАЛИБРОВКИ}")


# ---------------------------------------------------------------------------
# Запуск отладочной демки
# ---------------------------------------------------------------------------

def включить_демку(подключение: Подключение, слот: int = 0,
                   ускорение: bool = True) -> bool:
    """Выбирает слот демки и включает воспроизведение горячими клавишами."""
    if not подключение.мы_запустили or подключение.процесс is None:
        print("[демка] Воспроизведение доступно только при нашем запуске эмулятора")
        return False
    клавиатура = КлавиатураОкна(подключение.процесс.pid)
    окно = клавиатура.ждать_окно()
    if окно is None:
        print("[демка] Окно эмулятора не появилось за отведённое время")
        return False
    if not (0 <= слот <= 9):
        raise ValueError("Слот демки должен быть от 0 до 9")
    # Shift+слот открывает селектор и подсвечивает нужный слот,
    # Shift+F7 запускает воспроизведение («Movie playback started.»).
    print(f"[демка] Shift+{слот} — выбираем слот демки")
    клавиатура.нажать(0x30 + слот, с_шифтом=True)
    print("[демка] Shift+F7 — запускаем воспроизведение")
    клавиатура.нажать(VK_F7, с_шифтом=True)
    time.sleep(0.6)

    таблица = подключение.обнаружитель.таблица if подключение.обнаружитель else None
    активна = None
    if таблица and подключение.обнаружитель:
        for название, рва in [
            ("ActiveMovieMode", таблица.рва_режима_демки()),
            ("ActiveMovieStream", таблица.символы.get("__ZL17ActiveMovieStream")),
            ("CurrentMovie", таблица.рва_текущей_демки()),
        ]:
            if рва is None:
                continue
            try:
                адрес = подключение.обнаружитель.база_модуля + рва
                значение = int.from_bytes(подключение.память.read_bytes(адрес, 4), "little")
                print(f"[демка] {название} = {значение}")
                if название == "ActiveMovieMode":
                    активна = значение != 0
            except Exception:
                pass
    if активна is False:
        print("[демка] Воспроизведение не включилось: проверьте слот и клавиши")
        return False
    if ускорение:
        print("[демка] Ускорение задано параметром -nes.fps_ntsc при запуске")
    print("[демка] Демка длинная: ждём развития матча, телеметрия пишется всё время")
    return True


# ---------------------------------------------------------------------------
# Разведка ОЗУ: полные снимки и поиск настоящих адресов без чужих подсказок
# ---------------------------------------------------------------------------

def _слушать_метки(начало: float, файл: Path, стоп: threading.Event) -> None:
    """Пишет события, отмеченные горячими клавишами, на шкале скана (т = perf_counter - начало).

    Опрос через GetAsyncKeyState работает глобально, независимо от того, какое окно
    в фокусе, — можно играть в эмуляторе и жать клавиши-метки. Фронт нажатия
    фиксируется один раз (по переходу «не нажата -> нажата»).
    """
    user32 = ctypes.windll.user32
    предыдущее = {код: False for код in КЛАВИШИ_МЕТОК}
    файл.parent.mkdir(parents=True, exist_ok=True)
    with файл.open("w", encoding="utf-8") as поток:
        while not стоп.is_set():
            for код, имя in КЛАВИШИ_МЕТОК.items():
                нажата = bool(user32.GetAsyncKeyState(код) & 0x8000)
                if нажата and not предыдущее[код]:
                    t = round(time.perf_counter() - начало, 3)
                    поток.write(json.dumps({"т": t, "событие": имя}, ensure_ascii=False) + "\n")
                    поток.flush()
                    print(f"[метка] {t:7.1f} с — {имя}")
                предыдущее[код] = нажата
            time.sleep(0.01)


class РазведчикОЗУ:
    """Пишет изменения всех 8192 байт и ищет ячейки счёта/владельца/статуса."""

    def __init__(self, подключение: Подключение):
        self.подключение = подключение
        self.предыдущий: bytes | None = None
        self.номер_кадра = 0

    def собрать(self, секунд: float, частота: int = 10,
                файл_стопа: Path | None = ФАЙЛ_СТОПА,
                метки: bool = False) -> None:
        КАТАЛОГ_ВЫГРУЗКИ.mkdir(parents=True, exist_ok=True)
        период = 1.0 / частота
        начало = time.perf_counter()
        стоп_меток = threading.Event()
        if метки:
            threading.Thread(
                target=_слушать_метки,
                args=(начало, ФАЙЛ_СОБЫТИЙ, стоп_меток),
                daemon=True,
            ).start()
            print("[метки] Включён сбор событий: Q пас, W перехват, E удар, "
                  "R владелец, T гол, F12 конец")
        следующий = начало
        последний_отчёт = начало
        print(f"[разведка] Полные снимки ОЗУ: {секунд:.0f} с, {частота} Гц, "
              f"файл {ФАЙЛ_ДЕЛЬТ_ОЗУ}")
        with ФАЙЛ_ДЕЛЬТ_ОЗУ.open("w", encoding="utf-8") as файл:
            try:
                while time.perf_counter() - начало < секунд:
                    if файл_стопа is not None and Path(файл_стопа).exists():
                        print("[разведка] Сигнал остановки, сохраняем результат")
                        break
                    if not self.подключение.процесс_жив():
                        print("[разведка] Эмулятор завершился")
                        break
                    try:
                        кадр = self.подключение.прочитать_кадр()
                    except Exception as ошибка:
                        print(f"[разведка] Ошибка чтения: {ошибка}")
                        break
                    if len(кадр) != РАЗМЕР_ОЗУ:
                        continue
                    self.номер_кадра += 1
                    прошло = time.perf_counter() - начало
                    if self.предыдущий is None:
                        изменения = {
                            hex(i): кадр[i] for i in range(РАЗМЕР_ОЗУ) if кадр[i] != 0
                        }
                        запись = {"т": round(прошло, 3), "к": self.номер_кадра,
                                  "п": "полный", "д": изменения}
                    else:
                        изменения = {
                            hex(i): кадр[i] for i in range(РАЗМЕР_ОЗУ)
                            if кадр[i] != self.предыдущий[i]
                        }
                        запись = {"т": round(прошло, 3), "к": self.номер_кадра,
                                  "п": "дельта", "д": изменения}
                    файл.write(json.dumps(запись, ensure_ascii=False) + "\n")
                    self.предыдущий = кадр
                    if time.perf_counter() - последний_отчёт >= 15:
                        последний_отчёт = time.perf_counter()
                        print(f"[разведка] {прошло:6.1f} с | кадров {self.номер_кадра:5d} "
                              f"| изменений в последнем снимке {len(изменения)}")
                        файл.flush()
                    следующий += период
                    пауза = следующий - time.perf_counter()
                    if пауза > 0:
                        time.sleep(пауза)
                    else:
                        следующий = time.perf_counter()
            except KeyboardInterrupt:
                print("\n[разведка] Остановка по Ctrl+C")
        стоп_меток.set()
        print(f"[разведка] Собрано снимков: {self.номер_кадра}")
        self.проанализировать()

    def проанализировать(self) -> None:
        """Восстанавливает историю каждого байта и ранжирует кандидатов."""
        if not ФАЙЛ_ДЕЛЬТ_ОЗУ.is_file():
            return
        память = bytearray(РАЗМЕР_ОЗУ)
        число_изменений = [0] * РАЗМЕР_ОЗУ
        значения: list[Counter] = [Counter() for _ in range(РАЗМЕР_ОЗУ)]
        инкременты = [0] * РАЗМЕР_ОЗУ
        снимков = 0
        with ФАЙЛ_ДЕЛЬТ_ОЗУ.open("r", encoding="utf-8") as файл:
            for строка in файл:
                запись = json.loads(строка)
                снимков += 1
                for ключ, новое in запись["д"].items():
                    адрес = int(ключ, 16)
                    старое = память[адрес]
                    if старое != новое:
                        число_изменений[адрес] += 1
                        if новое == (старое + 1) & 0xFF:
                            инкременты[адрес] += 1
                    память[адрес] = новое
                    значения[адрес][новое] += 1

        счёт_кандидаты = []
        владелец_кандидаты = []
        статус_кандидаты = []
        for адрес in range(РАЗМЕР_ОЗУ):
            изменений = число_изменений[адрес]
            if изменений == 0:
                continue
            набор = значения[адрес]
            максимум = max(набор)
            разных = len(набор)
            # Счёт: редкие изменения, маленькие значения, в основном +1.
            if 1 <= изменений <= 40 and максимум <= 9 and инкременты[адрес] >= 1:
                счёт_кандидаты.append({
                    "адрес": hex(адрес), "изменений": изменений,
                    "инкрементов": инкременты[адрес],
                    "значения": dict(набор.most_common(8)),
                    "оценка": round(инкременты[адрес] / изменений, 2),
                })
            # Владелец: много переключений, значения в пределах 12 слотов.
            if изменений >= 20 and максимум <= 11 and разных >= 3:
                владелец_кандидаты.append({
                    "адрес": hex(адрес), "изменений": изменений,
                    "разных_значений": разных,
                    "значения": dict(набор.most_common(8)),
                })
            # Статус: несколько устойчивых кодов, много переключений.
            if изменений >= 20 and 2 <= разных <= 8 and максимум <= 32:
                статус_кандидаты.append({
                    "адрес": hex(адрес), "изменений": изменений,
                    "разных_значений": разных,
                    "значения": dict(набор.most_common(8)),
                })

        счёт_кандидаты.sort(key=lambda з: (-з["оценка"], -з["изменений"]))
        владелец_кандидаты.sort(key=lambda з: -з["изменений"])
        статус_кандидаты.sort(key=lambda з: -з["изменений"])
        итог = {
            "время": datetime.now().isoformat(timespec="seconds"),
            "снимков": снимков,
            "примечание": "Кандидаты получены из реальных изменений ОЗУ, "
                          "без использования адресных карт из сторонних подсказок",
            "адреса_из_брифа_проверены": {
                "$006B": {"изменений": число_изменений[0x6B]},
                "$006C": {"изменений": число_изменений[0x6C]},
                "$003A": {"изменений": число_изменений[0x3A]},
                "$0085": {"изменений": число_изменений[0x85]},
                "$0086": {"изменений": число_изменений[0x86]},
                "$0010": {"изменений": число_изменений[0x10]},
                "$0020": {"изменений": число_изменений[0x20]},
            },
            "кандидаты_на_счёт": счёт_кандидаты[:40],
            "кандидаты_на_владельца": владелец_кандидаты[:40],
            "кандидаты_на_статус": статус_кандидаты[:40],
        }
        ФАЙЛ_КАНДИДАТОВ.write_text(
            json.dumps(итог, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"[разведка] Проверка адресов из брифа: {итог['адреса_из_брифа_проверены']}")
        print(f"[разведка] Кандидатов: счёт {len(счёт_кандидаты)}, "
              f"владелец {len(владелец_кандидаты)}, статус {len(статус_кандидаты)}")
        print(f"[разведка] Записано: {ФАЙЛ_КАНДИДАТОВ}")


# ---------------------------------------------------------------------------
# Индивидуальная статистика и рейтинг
# ---------------------------------------------------------------------------

def команда_слота(слот: int) -> int:
    return 1 if слот < 6 else 2


@dataclass
class Игрок:
    слот: int
    команда: int
    роль: str
    кадры_владения: int = 0
    точные_пасы: int = 0
    приёмы: int = 0
    перехваты: int = 0
    потери: int = 0
    удары_в_створ: int = 0
    голы: int = 0
    голевые_передачи: int = 0

    def в_словарь(self, владение_процент: float, рейтинг: float) -> dict:
        return {
            "слот": self.слот, "команда": self.команда, "роль": self.роль,
            "владение_процент": владение_процент,
            "кадры_владения": self.кадры_владения,
            "точные_пасы": self.точные_пасы, "приёмы": self.приёмы,
            "перехваты": self.перехваты, "потери": self.потери,
            "удары_в_створ": self.удары_в_створ,
            "голы": self.голы, "голевые_передачи": self.голевые_передачи,
            "рейтинг_матча": рейтинг,
        }


class ТрекерМатча:
    """Опрос 60 FPS, события матча и структурированный отчёт."""

    def __init__(self, подключение: Подключение, файл_отчёта: Path = ФАЙЛ_ОТЧЁТА,
                 секунд_на_тайм: float = 0, секунд_работы: float = 0,
                 файл_карты_фаз: Path | None = ФАЙЛ_КАРТЫ_ФАЗ):
        self.подключение = подключение
        self.файл_отчёта = Path(файл_отчёта)
        self.секунд_на_тайм = секунд_на_тайм
        self.секунд_работы = секунд_работы
        self.игроки = [
            Игрок(слот, команда_слота(слот), РОЛИ_СЛОТОВ[слот]) for слот in range(12)
        ]
        self.номер_кадра = 0
        self.счёт = (0, 0)
        self.голы: list[dict] = []
        self.фаза = (0, 0)
        self.поле_матча: dict | None = None       # идентификатор стадиона/поля
        self.текущая_фаза_поля: dict | None = None  # декодированная фаза $005C
        self.поверхность: dict | None = None      # поверхность+влажность $05FB
        self.погода: dict | None = None           # погода $0466 + дождь/ветер
        self.кадры_владения = {1: 0, 2: 0, 0: 0}
        self.коды_статуса: dict[int, int] = {}
        self.коды_фазы: dict[str, int] = {}
        self.предыдущий_владелец: int | None = None
        self.последний_владелец: int | None = None
        self.последний_пас: tuple[int, int, int] | None = None
        self.кандидат_на_удар: tuple[int, int] | None = None
        self.точные_пасы = {1: 0, 2: 0}
        self.перехваты = {1: 0, 2: 0}
        self.удары_в_створ = {1: 0, 2: 0}
        self.отчёт_о_перерыве = False
        self.отчёт_о_конце = False
        self.служебные_кадры = 0
        self.счёт_инициализирован = False
        self.карта_задана = False
        self.фазы_матча: set[str] = set()
        self.фазы_перерыва: set[str] = set()
        self.фазы_конца: set[str] = set()
        if файл_карты_фаз is not None:
            self._загрузить_карту_фаз(Path(файл_карты_фаз))

    def _загрузить_карту_фаз(self, путь: Path) -> None:
        if not путь.is_file():
            return
        try:
            данные = json.loads(путь.read_text(encoding="utf-8"))
        except Exception as ошибка:
            print(f"[внимание] Не прочитана карта фаз: {ошибка}")
            return
        if данные.get("пригодна") is False or not данные.get("матч"):
            print("[внимание] Карта фаз предварительная (нет голов/смен фаз), "
                  "пока не фильтруем кадры. Нужна запись реального матча.")
            return
        self.фазы_матча = set(данные.get("матч", []))
        self.фазы_перерыва = set(данные.get("перерыв", []))
        self.фазы_конца = set(данные.get("конец", []))
        self.карта_задана = bool(self.фазы_матча or self.фазы_перерыва or self.фазы_конца)
        print(f"[калибровка] Карта фаз загружена: {данные}")

    @staticmethod
    def _выбрать_владельца(кадр: bytes) -> int | None:
        for адрес in (АДРЕС_ВЛАДЕЛЕЦ, АДРЕС_КАСАНИЕ):
            значение = кадр[адрес]
            if 0 <= значение <= 11:
                return значение
        return None

    def _учесть_удар(self, атакующий: int | None) -> None:
        if атакующий is None or not (0 <= атакующий <= 11):
            return
        self.игроки[атакующий].удары_в_створ += 1
        self.удары_в_створ[команда_слота(атакующий)] += 1

    def _учесть_гол(self, команда: int, автор: int | None) -> None:
        игровое_время = round(self.номер_кадра / ЧАСТОТА_ОПРОСА, 2)
        запись = {
            "команда": команда,
            "автор_слот": автор,
            "автор_роль": РОЛИ_СЛОТОВ[автор] if автор is not None else "не определён",
            "игровое_время_сек": игровое_время,
            "счёт_после_гола": list(self.счёт),
        }
        if автор is not None and self.последний_пас is not None:
            откуда, куда, кадр_паса = self.последний_пас
            if (куда == автор and команда_слота(откуда) == команда
                    and self.номер_кадра - кадр_паса <= 5 * ЧАСТОТА_ОПРОСА):
                self.игроки[откуда].голевые_передачи += 1
                запись["ассистент_слот"] = откуда
        self.голы.append(запись)
        print(f"[гол] Команда {команда}, слот {автор}, время {игровое_время} с, счёт {self.счёт}")
        self._учесть_удар(автор)
        self.сохранить_отчёт("гол")

    def обработать_кадр(self, кадр: bytes) -> None:
        self.номер_кадра += 1
        счёт = (кадр[АДРЕС_СЧЁТ_1], кадр[АДРЕС_СЧЁТ_2])
        фаза = (кадр[АДРЕС_ФАЗА_1], кадр[АДРЕС_ФАЗА_2])
        владелец = self._выбрать_владельца(кадр)
        статус = кадр[АДРЕС_СТАТУС_МЯЧА]
        self.фаза = фаза
        # --- детекция поля: фаза игры ($005C) + стадион ($05F2/$05F4) ---
        self.текущая_фаза_поля = детектор_поля.decode_phase(кадр[АДРЕС_ФАЗА_ПОЛЯ])
        self.поверхность = детектор_поля.decode_surface(кадр[АДРЕС_ПОВЕРХНОСТЬ])
        ветер = детектор_поля.decode_wind(
            кадр[АДРЕС_СТОРОНА_ВЕТРА], кадр[АДРЕС_ВЕТЕР_SPD_X_HI],
            кадр[АДРЕС_ВЕТЕР_SPD_X_LO],
        )
        self.погода = {
            **детектор_поля.decode_weather(
                кадр[АДРЕС_ПОГОДА], кадр[АДРЕС_ОБЪЁМ_ДОЖДЯ],
                кадр[АДРЕС_СИЛА_ВЕТРА], кадр[АДРЕС_СТОРОНА_ВЕТРА],
            ),
            "ветер_направление": ветер["направление"],
            "ветер_скорость": ветер["скорость_X"],
        }
        банк_поля = кадр[АДРЕС_БАНК_ФОНА_ПОЛЯ]
        if банк_поля != 0:
            было = self.поле_матча
            self.поле_матча = детектор_поля.decode_field(
                банк_поля, кадр[АДРЕС_ЦВЕТ_ПОЛЯ] or None
            )
            if было is None or было.get("банк") != self.поле_матча.get("банк"):
                п = self.поверхность
                print(f"[поле] Определено поле: {self.поле_матча['название']} "
                      f"(сигнатура {self.поле_матча['сигнатура']}), "
                      f"поверхность: {п['поверхность']}, "
                      f"влажность {п['влажность_процент']}% ({п['состояние']})")
        self.коды_статуса[статус] = self.коды_статуса.get(статус, 0) + 1
        ключ_фазы = f"{фаза[0]:02X}:{фаза[1]:02X}"
        self.коды_фазы[ключ_фазы] = self.коды_фазы.get(ключ_фазы, 0) + 1

        if счёт[0] > МАКСИМАЛЬНЫЙ_СЧЁТ or счёт[1] > МАКСИМАЛЬНЫЙ_СЧЁТ:
            self.служебные_кадры += 1
            return
        if not self.счёт_инициализирован:
            self.счёт_инициализирован = True
            self.счёт = счёт
            print(f"[матч] Первый корректный кадр, начальный счёт: {счёт}")

        if self.карта_задана:
            if ключ_фазы in self.фазы_конца and not self.отчёт_о_конце:
                self.отчёт_о_конце = True
                self.сохранить_отчёт("конец матча")
            if ключ_фазы in self.фазы_перерыва and not self.отчёт_о_перерыве:
                self.отчёт_о_перерыве = True
                self.сохранить_отчёт("перерыв между таймами")
            if self.фазы_матча and ключ_фазы not in self.фазы_матча:
                return

        if счёт[0] < self.счёт[0] or счёт[1] < self.счёт[1]:
            print("[матч] Счёт сброшен, начинаем новый матч")
            self.счёт = счёт
        else:
            for индекс, команда in ((0, 1), (1, 2)):
                if счёт[индекс] > self.счёт[индекс]:
                    автор = self.последний_владелец
                    if автор is None or команда_слота(автор) != команда:
                        автор = None
                    else:
                        self.игроки[автор].голы += 1
                    self.счёт = счёт
                    self._учесть_гол(команда, автор)

        if владелец is None:
            self.кадры_владения[0] += 1
        else:
            self.кадры_владения[команда_слота(владелец)] += 1
            self.игроки[владелец].кадры_владения += 1
            self.последний_владелец = владелец

        прежний = self.предыдущий_владелец
        if прежний is not None and владелец is not None and прежний != владелец:
            if команда_слота(прежний) == команда_слота(владелец):
                self.игроки[прежний].точные_пасы += 1
                self.игроки[владелец].приёмы += 1
                self.точные_пасы[команда_слота(прежний)] += 1
                self.последний_пас = (прежний, владелец, self.номер_кадра)
            else:
                self.игроки[владелец].перехваты += 1
                self.игроки[прежний].потери += 1
                self.перехваты[команда_слота(владелец)] += 1

        if владелец is None and прежний is not None:
            self.кандидат_на_удар = (прежний, self.номер_кадра)
        elif владелец is not None and self.кандидат_на_удар is not None:
            атакующий, кадр_старта = self.кандидат_на_удар
            if self.номер_кадра - кадр_старта <= 3 * ЧАСТОТА_ОПРОСА:
                if владелец in (СЛОТ_ВРАТАРЬ_1, СЛОТ_ВРАТАРЬ_2):
                    if команда_слота(владелец) != команда_слота(атакующий):
                        self._учесть_удар(атакующий)
            self.кандидат_на_удар = None
        self.предыдущий_владелец = владелец

        if self.секунд_на_тайм > 0:
            секунд = self.номер_кадра / ЧАСТОТА_ОПРОСА
            if not self.отчёт_о_перерыве and секунд >= self.секунд_на_тайм:
                self.отчёт_о_перерыве = True
                self.сохранить_отчёт("перерыв между таймами")
            if not self.отчёт_о_конце and секунд >= 2 * self.секунд_на_тайм:
                self.отчёт_о_конце = True
                self.сохранить_отчёт("конец матча")

    def владение_проценты(self) -> dict:
        всего = sum(self.кадры_владения.values()) or 1
        return {
            "команда_1": round(100 * self.кадры_владения[1] / всего, 2),
            "команда_2": round(100 * self.кадры_владения[2] / всего, 2),
            "без_контроля": round(100 * self.кадры_владения[0] / всего, 2),
        }

    def рейтинг(self, игрок: Игрок) -> float:
        всего = sum(self.кадры_владения.values()) or 1
        доля = игрок.кадры_владения / всего
        свои, чужие = (
            (self.счёт[0], self.счёт[1]) if игрок.команда == 1
            else (self.счёт[1], self.счёт[0])
        )
        победа = 0.3 if свои > чужие else 0.0
        значение = (
            6.0 + 1.2 * игрок.голы + 0.8 * игрок.голевые_передачи
            + 0.25 * игрок.удары_в_створ + 0.05 * игрок.точные_пасы
            + 0.02 * игрок.приёмы + 0.15 * игрок.перехваты
            - 0.08 * игрок.потери + 2.0 * доля + победа
        )
        return round(max(0.0, min(10.0, значение)), 2)

    def собрать_отчёт(self, причина: str) -> dict:
        владение = self.владение_проценты()
        игроки = []
        for игрок in self.игроки:
            всего_команды = self.кадры_владения[игрок.команда] or 1
            игроки.append(игрок.в_словарь(
                round(100 * игрок.кадры_владения / всего_команды, 2),
                self.рейтинг(игрок),
            ))
        return {
            "время_формирования": datetime.now().isoformat(timespec="seconds"),
            "причина": причина,
            "ром": str(self.подключение.файл_рома),
            "указатель_памяти_в_этом_процессе": f"0x{self.подключение.база:08x}",
            "способ_обнаружения_памяти": self.подключение.источник_адреса,
            "режим_подключения": (
                "запуск эмулятора" if self.подключение.мы_запустили
                else "подключение к идущему матчу"
            ),
            "кадр": self.номер_кадра,
            "игровое_время_сек": round(self.номер_кадра / ЧАСТОТА_ОПРОСА, 2),
            "счёт": {"команда_1": self.счёт[0], "команда_2": self.счёт[1]},
            "фаза": {"$0010": self.фаза[0], "$0020": self.фаза[1]},
            "поле": self.поле_матча,
            "фаза_поля": self.текущая_фаза_поля,
            "поверхность": self.поверхность,
            "погода": self.погода,
            "голы": self.голы,
            "владение": владение,
            "команды": {
                "1": {"точные_пасы": self.точные_пасы[1],
                      "перехваты": self.перехваты[1],
                      "удары_в_створ": self.удары_в_створ[1]},
                "2": {"точные_пасы": self.точные_пасы[2],
                      "перехваты": self.перехваты[2],
                      "удары_в_створ": self.удары_в_створ[2]},
            },
            "игроки": игроки,
            "сырая_телеметрия_для_калибровки": {
                "коды_статуса_мяча": {str(к): ч for к, ч in sorted(self.коды_статуса.items())},
                "коды_фазы": self.коды_фазы,
                "кадры_владения": self.кадры_владения,
                "служебные_кадры_до_старта_игры": self.служебные_кадры,
                "карта_фаз_задана": self.карта_задана,
            },
            "примечание": (
                "Удары в створ определяются эвристикой «свободный полёт -> владение "
                "вратарём соперника»; коды фаз и статуса мяча берутся из phase_map.json "
                "и calibration.json, построенных по демке или живому матчу."
            ),
        }

    def сохранить_отчёт(self, причина: str) -> None:
        данные = self.собрать_отчёт(причина)
        self.файл_отчёта.parent.mkdir(parents=True, exist_ok=True)
        временный = self.файл_отчёта.with_name(self.файл_отчёта.name + ".tmp")
        временный.write_text(
            json.dumps(данные, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(временный, self.файл_отчёта)
        print(f"[отчёт] {причина} -> {self.файл_отчёта}")

    def запустить(self) -> None:
        print("=== СБОР СТАТИСТИКИ МАТЧА (60 FPS) ===")
        if not self.карта_задана:
            print("[внимание] Карта фаз не задана: все кадры с корректным счётом "
                  "считаются игровыми. Запустите --replay или --calibrate.")
        self.сохранить_отчёт("начало матча")
        следующий = time.perf_counter()
        try:
            while True:
                if not self.подключение.процесс_жив():
                    print("[матч] Эмулятор завершился")
                    break
                try:
                    кадр = self.подключение.прочитать_кадр()
                except Exception as ошибка:
                    print(f"[ошибка] Не удалось прочитать ОЗУ: {ошибка}")
                    break
                if len(кадр) == РАЗМЕР_ОЗУ:
                    self.обработать_кадр(кадр)
                if self.отчёт_о_конце:
                    break
                if (self.секунд_работы > 0
                        and self.номер_кадра / ЧАСТОТА_ОПРОСА >= self.секунд_работы):
                    print("[матч] Достигнут предел времени сбора")
                    break
                следующий += ПЕРИОД_КАДРА
                пауза = следующий - time.perf_counter()
                if пауза > 0:
                    time.sleep(пауза)
                else:
                    следующий = time.perf_counter()
        except KeyboardInterrupt:
            print("\n[матч] Остановка по Ctrl+C")
        finally:
            if not self.отчёт_о_конце:
                self.сохранить_отчёт("конец матча")
            print(f"[матч] Обработано кадров: {self.номер_кадра}, итоговый счёт: {self.счёт}")


# ---------------------------------------------------------------------------
# Точка входа
# ---------------------------------------------------------------------------

def главная() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    парсер = argparse.ArgumentParser(
        description="Телеметрия и статистика матча Goal 3 NST [T358].nes"
    )
    парсер.add_argument("--test", action="store_true",
                        help="первый шаг: запуск, поиск ОЗУ, чтение 64 байт, вывод консоли")
    парсер.add_argument("--track", action="store_true",
                        help="сбор статистики 60 FPS и отчёт last_match.json")
    парсер.add_argument("--attach", action="store_true",
                        help="ПОДКЛЮЧИТЬСЯ к уже идущему процессу mednafen.exe (прямой матч)")
    парсер.add_argument("--wait", action="store_true",
                        help="ждать появления mednafen.exe вместо немедленной ошибки")
    парсер.add_argument("--watch", action="store_true",
                        help="«я играю — ты читаешь»: ждать процесс, подключиться "
                             "и показывать живые показания, затем откалибровать коды")
    парсер.add_argument("--pid", type=int, default=None,
                        help="PID процесса для --attach (иначе ищется автоматически)")
    парсер.add_argument("--progress-seconds", type=float, default=2.0,
                        help="как часто печатать живые показания, секунд")
    парсер.add_argument("--stop-file", type=Path, default=ФАЙЛ_СТОПА,
                        help="создание этого файла мягко останавливает чтение с анализом")
    парсер.add_argument("--replay", action="store_true",
                        help="отладка: проиграть демку .mcm и откалибровать коды")
    парсер.add_argument("--scan", action="store_true",
                        help="разведка: полные снимки всех 8192 байт и поиск "
                             "настоящих адресов счёта/владельца/статуса")
    парсер.add_argument("--scan-rate", type=int, default=10,
                        help="частота полных снимков ОЗУ при --scan, Гц")
    парсер.add_argument("--mark-keys", action="store_true",
                        help="при --scan писать события по горячим клавишам "
                             "(Q пас, W перехват, E удар, R владелец, T гол, F12 конец)")
    парсер.add_argument("--calibrate", action="store_true",
                        help="собрать телеметрию и построить карту фаз (без статистики)")
    парсер.add_argument("--movie-slot", type=int, default=0,
                        help="слот демки 0..9 для --replay")
    парсер.add_argument("--emu-fps", type=int, default=240,
                        help="частота эмуляции при --replay (60 = реальное время, "
                             "240 = 4x, 480 = 8x); ключ -nes.fps_ntsc")
    парсер.add_argument("--sample-rate", type=int, default=240,
                        help="частота опроса ОЗУ при калибровке, Гц")
    парсер.add_argument("--no-ff", action="store_true",
                        help="не ускорять --replay (эквивалент --emu-fps 60)")
    парсер.add_argument("--emu", type=Path, default=ПАПКА_ЭМУЛЯТОРА,
                        help="папка эмулятора (в ней mednafen.exe)")
    парсер.add_argument("--rom", type=Path, default=ФАЙЛ_РОМА, help="путь к ROM")
    парсер.add_argument("--report", type=Path, default=ФАЙЛ_ОТЧЁТА, help="путь к JSON-отчёту")
    парсер.add_argument("--timeout", type=float, default=20.0,
                        help="таймаут поиска ОЗУ, секунд")
    парсер.add_argument("--console-lines", type=int, default=100,
                        help="сколько строк консоли печатать")
    парсер.add_argument("--half-seconds", type=float, default=0,
                        help="длительность тайма в секундах игрового времени")
    парсер.add_argument("--seconds", type=float, default=300.0,
                        help="длительность сбора для --track/--replay/--calibrate, секунд")
    парсер.add_argument("--phase-map", type=Path, default=ФАЙЛ_КАРТЫ_ФАЗ,
                        help="JSON с калибровкой фаз")
    парсер.add_argument("--address-map", type=Path, default=ФАЙЛ_КАРТЫ_АДРЕСОВ,
                        help="JSON с реальными адресами ОЗУ (заменяет адреса из брифа)")
    парсер.add_argument("--diff-window", nargs=2, type=float, metavar=("НАЧАЛО", "КОНЕЦ"),
                        help="показать байты, менявшиеся в этом окне telemetry, без запуска")
    настройки = парсер.parse_args()
    if настройки.diff_window:
        применить_карту_адресов(настройки.address_map)
        return проанализировать_окно(*настройки.diff_window)
    применить_карту_адресов(настройки.address_map)
    if настройки.watch:
        настройки.attach = True
        настройки.wait = True
        настройки.calibrate = True
    if настройки.calibrate or настройки.replay or настройки.scan:
        try:
            Path(настройки.stop_file).unlink(missing_ok=True)
        except OSError:
            pass

    подключение = Подключение(
        папка_эмулятора=настройки.emu,
        файл_рома=настройки.rom,
        таймаут=настройки.timeout,
    )
    try:
        частота_эмуляции = 60 if настройки.no_ff else настройки.emu_fps
        ключи_запуска = []
        if (настройки.replay or настройки.scan) and not настройки.attach and частота_эмуляции != 60:
            ключи_запуска = ["-nes.fps_ntsc", str(частота_эмуляции)]
            print(f"[запуск] Ускорение демки: nes.fps_ntsc={частота_эмуляции} "
                  f"({частота_эмуляции / 60:.0f}x)")
        if настройки.attach:
            подключение.подключиться(
                настройки.pid, ждать=настройки.wait,
                таймаут_ожидания=настройки.seconds,
            )
        else:
            подключение.запустить(ключи_запуска)
        подключение.дождаться_базы()

        if настройки.scan:
            if not настройки.attach:
                if not ФАЙЛ_ДЕМКИ.is_file():
                    raise FileNotFoundError(f"Не найдена демка: {ФАЙЛ_ДЕМКИ}")
                print(f"[демка] Файл: {ФАЙЛ_ДЕМКИ} ({ФАЙЛ_ДЕМКИ.stat().st_size} байт)")
                включить_демку(подключение, настройки.movie_slot, True)
            РазведчикОЗУ(подключение).собрать(
                настройки.seconds, частота=настройки.scan_rate,
                файл_стопа=настройки.stop_file,
                метки=настройки.mark_keys,
            )
        elif настройки.calibrate or настройки.replay:
            if настройки.replay and not настройки.attach:
                if not ФАЙЛ_ДЕМКИ.is_file():
                    raise FileNotFoundError(f"Не найдена демка: {ФАЙЛ_ДЕМКИ}")
                print(f"[демка] Файл: {ФАЙЛ_ДЕМКИ} ({ФАЙЛ_ДЕМКИ.stat().st_size} байт)")
                включить_демку(подключение, настройки.movie_slot, True)
            Калибровщик(подключение).собрать(
                настройки.seconds,
                частота=настройки.sample_rate,
                интервал_прогресса=настройки.progress_seconds,
                файл_стопа=настройки.stop_file,
            )
        elif настройки.track:
            трекер = ТрекерМатча(
                подключение, настройки.report, настройки.half_seconds,
                настройки.seconds, настройки.phase_map,
            )
            трекер.запустить()
        else:
            выполнить_тест(подключение, настройки.console_lines)
        return 0
    except Exception as ошибка:
        print(f"[ошибка] {type(ошибка).__name__}: {ошибка}", file=sys.stderr)
        return 1
    finally:
        подключение.остановить()


if __name__ == "__main__":
    raise SystemExit(главная())
