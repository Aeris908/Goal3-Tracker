#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Определение игроков, подключённых к netplay-серверу Mednafen.

Модуль только ЧИТАЕТ память процессов mednafen.exe (ReadProcessMemory).
Ничего не пишет, не нажимает клавиши, не трогает сеть.

Что именно читается
-------------------
Mednafen хранит состояние netplay в .bss (адреса — RVA, сняты из COFF-таблицы
символов самого exe, см. src/symbols_netplay.txt):

    OurNick             std::string              RVA 0xB1F9D0   свой ник
    LocalPlayersMask    uint32                   RVA 0xB1F9C8   свои контроллеры
    Joined              bool (uint32)            RVA 0xB1F9CC   вход выполнен
    PortLVtoVMap        uint8[16]                RVA 0xB1F9A0   локальный->виртуальный
    PortVtoLVMap        uint8[16]                RVA 0xB1F9B0   виртуальный->локальный
    TotalInputStateSize uint32                   RVA 0xB1F9C0   всего портов в игре
    PlayersList         std::map<string,uint32>  RVA ~0xB1F9EC  ростер: ник -> маска

`PlayersList` — это std::map (ник -> битовая маска виртуальных портов).
Именно её Mednafen показывает командой `/list` как «<ник> is player N».
Маска: бит 0 = игрок 1, бит 1 = игрок 2, ... бит 15 = игрок 16.
Маска 0 — наблюдатель (в самой игре это «a lurker»).

Почему это надёжно
------------------
1. Адреса взяты не наугад, а из таблицы символов exe (имена совпадают с
   исходником Mednafen 0.9.48: netplay.cpp, static std::map<...> PlayersList).
2. Ростер читается из красно-чёрного дерева std::map с проверкой:
   число обойдённых узлов должно совпасть с полем _M_node_count, ники должны
   быть печатными, маски — в пределах 16 бит, дубликатов быть не должно.
3. Каждый клиент знает ВЕСЬ ростер сервера, поэтому показания всех инстансов
   сверяются между собой (консенсус). Расхождения попадают в предупреждения,
   а не замалчиваются.
   Важно: это значит, что на другом компьютере достаточно ОДНОГО запущенного
   Mednafen — он покажет всех игроков сервера, а не только себя. Сервер при
   входе присылает новичку список уже сидящих (SendPlayerList в mednafen-server),
   дальше клиент получает события о входах/выходах/смене ника.
4. Свой ник и своя маска сверяются с записью в ростере: если расходятся —
   это сигнал, что раскладка памяти изменилась (например, другая сборка).

Публичный API
-------------
    снимок = собрать()                 # -> Снимок
    снимок.серверы                     # -> list[Сервер]
    снимок.игроки()                    # -> list[Игрок] по всем серверам
    снимок.в_json()                    # -> dict для JSON
    игроки()                           # короткий алиас: list[Игрок]

    английские алиасы: snapshot(), players(), Player, Server, Snapshot

CLI
---
    python netplay_players.py                 # таблица
    python netplay_players.py --json          # JSON
    python netplay_players.py --watch 2       # обновление каждые 2 с
    python netplay_players.py --selftest      # самопроверка инвариантов
    python netplay_players.py --pid 23340 -v  # один процесс, с диагностикой

Требования: Windows, Python 3.9+. Прав администратора не требует, если
процессы запущены от того же пользователя.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import socket
import struct
import sys
import time
from collections import Counter
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Sequence

# ---------------------------------------------------------------------------
# Win32
# ---------------------------------------------------------------------------

ЯДРО = ctypes.WinDLL("kernel32", use_last_error=True)
IPHLPAPI = ctypes.WinDLL("iphlpapi", use_last_error=True)

ЯДРО.OpenProcess.restype = wintypes.HANDLE
ЯДРО.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
ЯДРО.CloseHandle.argtypes = [wintypes.HANDLE]
ЯДРО.ReadProcessMemory.restype = wintypes.BOOL
ЯДРО.ReadProcessMemory.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
    ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
]
ЯДРО.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
ЯДРО.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
ЯДРО.Process32FirstW.restype = wintypes.BOOL
ЯДРО.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
ЯДРО.Process32NextW.restype = wintypes.BOOL
ЯДРО.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
ЯДРО.Module32FirstW.restype = wintypes.BOOL
ЯДРО.Module32FirstW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
ЯДРО.Module32NextW.restype = wintypes.BOOL
ЯДРО.Module32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]

ДОСТУП_ЧТЕНИЕ = 0x0400 | 0x0010          # QUERY_INFORMATION | VM_READ
СНИМОК_ПРОЦЕССОВ = 0x00000002
СНИМОК_МОДУЛЕЙ = 0x00000008 | 0x00000010  # SNAPMODULE | SNAPMODULE32
ИМЯ_ПРОЦЕССА = "mednafen.exe"


class ЗАПИСЬ_ПРОЦЕССА(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
    ]


class ЗАПИСЬ_МОДУЛЯ(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("th32ModuleID", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD), ("GlblcntUsage", wintypes.DWORD),
        ("ProccntUsage", wintypes.DWORD), ("modBaseAddr", ctypes.c_void_p),
        ("modBaseSize", wintypes.DWORD), ("hModule", ctypes.c_void_p),
        ("szModule", wintypes.WCHAR * 256), ("szExePath", wintypes.WCHAR * 260),
    ]


class СТРОКА_ТСП(ctypes.Structure):
    """MIB_TCPROW_OWNER_PID."""
    _fields_ = [
        ("dwState", wintypes.DWORD), ("dwLocalAddr", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD), ("dwRemoteAddr", wintypes.DWORD),
        ("dwRemotePort", wintypes.DWORD), ("dwOwningPid", wintypes.DWORD),
    ]


TCP_TABLE_OWNER_PID_ALL = 5
AF_INET = 2
TCP_ESTABLISHED = 5

# ---------------------------------------------------------------------------
# Карта памяти netplay (RVA относительно базы mednafen.exe)
# ---------------------------------------------------------------------------

RVA_СВОЙ_НИК = 0xB1F9D0
RVA_СВОЯ_МАСКА = 0xB1F9C8
RVA_ВОШЁЛ = 0xB1F9CC
RVA_КАРТА_ПОРТОВ_ЛВ = 0xB1F9A0
RVA_КАРТА_ПОРТОВ_ВЛ = 0xB1F9B0
RVA_ВСЕГО_ПОРТОВ = 0xB1F9C0
RVA_СВОИХ_ПОРТОВ = 0xB1F9C4
RVA_РОСТЕР = 0xB1F9E8          # символ PlayersList
RVA_РОСТЕР_ЗАГОЛОВОК = 0xB1F9EC  # фактический заголовок _Rb_tree в этой сборке
БАЗА_ПО_УМОЛЧАНИЮ = 0x400000

МАКС_ПОРТОВ = 16
МАКС_УЗЛОВ = 512
МАКС_ДЛИНА_НИКА = 255


# ---------------------------------------------------------------------------
# Модель данных
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Игрок:
    """Одна запись ростера: ник + занятые им контроллеры."""

    ник: str
    маска: int

    @property
    def контроллеры(self) -> tuple[int, ...]:
        """Номера контроллеров, начиная с 1 (как их показывает Mednafen)."""
        return tuple(i + 1 for i in range(МАКС_ПОРТОВ) if self.маска >> i & 1)

    @property
    def роль(self) -> str:
        номера = self.контроллеры
        if not номера:
            return "наблюдатель"
        if len(номера) == 1:
            return f"игрок {номера[0]}"
        return "игроки " + ", ".join(str(n) for n in номера)

    @property
    def наблюдатель(self) -> bool:
        return self.маска == 0

    def в_json(self) -> dict:
        return {
            "ник": self.ник,
            "маска": self.маска,
            "маска_hex": f"0x{self.маска:04X}",
            "контроллеры": list(self.контроллеры),
            "роль": self.роль,
        }


@dataclass
class Инстанс:
    """Один процесс mednafen.exe."""

    pid: int
    база: int = 0
    свой_ник: str | None = None
    вошёл: bool = False
    своя_маска: int = 0
    ростер: dict[str, int] = field(default_factory=dict)
    всего_портов: int = 0
    свои_порты: int = 0
    сервер: tuple[str, int] | None = None
    ошибки: list[str] = field(default_factory=list)

    @property
    def живой(self) -> bool:
        return self.база != 0 and not self.ошибки

    def в_json(self) -> dict:
        return {
            "pid": self.pid,
            "свой_ник": self.свой_ник,
            "вошёл": self.вошёл,
            "своя_маска": self.своя_маска,
            "свои_контроллеры": [i + 1 for i in range(МАКС_ПОРТОВ) if self.своя_маска >> i & 1],
            "сервер": ({"адрес": self.сервер[0], "порт": self.сервер[1]}
                       if self.сервер else None),
            "игроков_в_ростере": len(self.ростер),
            "всего_портов": self.всего_портов,
            "ошибки": list(self.ошибки),
        }


@dataclass
class Сервер:
    """Netplay-сервер, собранный по показаниям всех локальных инстансов."""

    адрес: str
    порт: int
    игроки: list[Игрок]
    инстансы: list[int]
    предупреждения: list[str] = field(default_factory=list)

    @property
    def адрес_строкой(self) -> str:
        return f"{self.адрес}:{self.порт}" if self.порт else self.адрес

    def в_json(self) -> dict:
        return {
            "адрес": self.адрес,
            "порт": self.порт,
            "игроков": len(self.игроки),
            "инстансов": len(self.инстансы),
            "игроки": [и.в_json() for и in self.игроки],
            "инстансы_pid": sorted(self.инстансы),
            "предупреждения": list(self.предупреждения),
        }


@dataclass
class Снимок:
    """Результат одного опроса: все серверы и все инстансы."""

    время: str
    серверы: list[Сервер]
    инстансы: list[Инстанс]
    предупреждения: list[str] = field(default_factory=list)

    def игроки(self) -> list[Игрок]:
        return [и for с in self.серверы for и in с.игроки]

    def в_json(self) -> dict:
        return {
            "время": self.время,
            "серверы": [с.в_json() for с in self.серверы],
            "всего_игроков": len(self.игроки()),
            "инстансы": [и.в_json() for и in self.инстансы],
            "неподключённые": [
                {"pid": и.pid, "ник": и.свой_ник}
                for и in self.инстансы if not и.вошёл
            ],
            "предупреждения": list(self.предупреждения),
        }


# ---------------------------------------------------------------------------
# Низкий уровень: процесс и чтение памяти
# ---------------------------------------------------------------------------

class ОшибкаЧтения(RuntimeError):
    pass


def пиды_меднафена() -> list[int]:
    """Все живые процессы mednafen.exe, в порядке возрастания PID."""
    снимок = ЯДРО.CreateToolhelp32Snapshot(СНИМОК_ПРОЦЕССОВ, 0)
    if снимок in (None, wintypes.HANDLE(-1).value):
        return []
    итог: list[int] = []
    запись = ЗАПИСЬ_ПРОЦЕССА()
    запись.dwSize = ctypes.sizeof(запись)
    try:
        есть = ЯДРО.Process32FirstW(снимок, ctypes.byref(запись))
        while есть:
            if запись.szExeFile.lower() == ИМЯ_ПРОЦЕССА:
                итог.append(int(запись.th32ProcessID))
            запись.dwSize = ctypes.sizeof(запись)
            есть = ЯДРО.Process32NextW(снимок, ctypes.byref(запись))
    finally:
        ЯДРО.CloseHandle(снимок)
    return sorted(итог)


def _база_через_модули(pid: int) -> int:
    """Адрес загрузки образа (учитывает ASLR, если он вдруг включён)."""
    снимок = ЯДРО.CreateToolhelp32Snapshot(СНИМОК_МОДУЛЕЙ, pid)
    if снимок in (None, wintypes.HANDLE(-1).value):
        return 0
    запись = ЗАПИСЬ_МОДУЛЯ()
    запись.dwSize = ctypes.sizeof(запись)
    try:
        есть = ЯДРО.Module32FirstW(снимок, ctypes.byref(запись))
        while есть:
            if запись.szModule.lower() == ИМЯ_ПРОЦЕССА:
                return int(запись.modBaseAddr or 0)
            запись.dwSize = ctypes.sizeof(запись)
            есть = ЯДРО.Module32NextW(снимок, ctypes.byref(запись))
    finally:
        ЯДРО.CloseHandle(снимок)
    return 0


class ПроцессМеднафена:
    """Read-only обёртка над процессом. Работает как контекстный менеджер."""

    def __init__(self, pid: int):
        self.pid = pid
        self._handle = ЯДРО.OpenProcess(ДОСТУП_ЧТЕНИЕ, False, pid)
        if not self._handle:
            код = ctypes.get_last_error()
            подсказка = " (нужны права администратора?)" if код == 5 else ""
            raise ОшибкаЧтения(f"OpenProcess PID {pid}: ошибка {код}{подсказка}")
        self.база = self._определить_базу()

    # -- база образа ------------------------------------------------------
    def _определить_базу(self) -> int:
        база = _база_через_модули(self.pid)
        if база and self._похоже_на_pe(база):
            return база
        if self._похоже_на_pe(БАЗА_ПО_УМОЛЧАНИЮ):
            return БАЗА_ПО_УМОЛЧАНИЮ
        return 0

    def _похоже_на_pe(self, адрес: int) -> bool:
        заголовок = self.прочитать(адрес, 0x40)
        if not заголовок or заголовок[:2] != b"MZ":
            return False
        смещение = struct.unpack_from("<I", заголовок, 0x3C)[0]
        печать = self.прочитать(адрес + смещение, 4)
        return bool(печать) and печать[:2] == b"PE"

    # -- чтение -----------------------------------------------------------
    def прочитать(self, адрес: int, размер: int) -> bytes | None:
        if not адрес or размер <= 0:
            return None
        буфер = ctypes.create_string_buffer(размер)
        прочитано = ctypes.c_size_t()
        ок = ЯДРО.ReadProcessMemory(
            self._handle, ctypes.c_void_p(адрес), буфер, размер, ctypes.byref(прочитано)
        )
        if not ок:
            return None
        return буфер.raw[:прочитано.value]

    def u32(self, rva: int) -> int | None:
        данные = self.прочитать(self.база + rva, 4)
        return struct.unpack("<I", данные)[0] if данные and len(данные) == 4 else None

    def байты(self, rva: int, размер: int) -> bytes | None:
        return self.прочитать(self.база + rva, размер)

    def строка(self, rva: int) -> str | None:
        """Чтение libstdc++ std::string (cxx11 ABI: ptr, len, SSO[16])."""
        return self._строка_по_адресу(self.база + rva)

    def _строка_по_адресу(self, адрес: int) -> str | None:
        заголовок = self.прочитать(адрес, 24)
        if not заголовок or len(заголовок) < 24:
            return None
        указатель, длина = struct.unpack_from("<II", заголовок, 0)
        if длина == 0:
            return ""
        if длина > МАКС_ДЛИНА_НИКА:
            return None
        if указатель == адрес + 8:                      # SSO — строка внутри объекта
            сырые = заголовок[8:8 + длина]
        else:
            сырые = self.прочитать(указатель, длина)
        if not сырые or len(сырые) != длина:
            return None
        return _декодировать(сырые)

    def закрыть(self) -> None:
        if self._handle:
            ЯДРО.CloseHandle(self._handle)
            self._handle = None

    def __enter__(self) -> "ПроцессМеднафена":
        return self

    def __exit__(self, *_):
        self.закрыть()


def _декодировать(сырые: bytes) -> str | None:
    """Ник в Mednafen — UTF-8; на всякий случай пробуем cp1251 и latin-1."""
    for кодек in ("utf-8", "cp1251", "latin-1"):
        try:
            текст = сырые.decode(кодек)
        except UnicodeDecodeError:
            continue
        if not текст:
            return ""
        if any(ord(c) < 32 for c in текст):
            return None
        return текст
    return None


# ---------------------------------------------------------------------------
# Ростер: обход std::map<string,uint32>
# ---------------------------------------------------------------------------

def _прочитать_узел(процесс: ПроцессМеднафена, адрес: int) -> tuple[int, int, int, str, int] | None:
    """Узел _Rb_tree: color,parent,left,right (16) | std::string (24) | uint32 (4)."""
    данные = процесс.прочитать(адрес, 44)
    if not данные or len(данные) < 44:
        return None
    _, _, лево, право = struct.unpack_from("<IIII", данные, 0)
    ник = процесс._строка_по_адресу(адрес + 16)
    if ник is None:
        return None
    маска = struct.unpack_from("<I", данные, 40)[0]
    return лево, право, маска, ник, адрес


def _обойти_дерево(процесс: ПроцессМеднафена, корень: int, предел: int) -> dict[str, int] | None:
    """Обход в глубину. None — если структура невалидна."""
    if not корень:
        return {}
    итог: dict[str, int] = {}
    посещено: set[int] = set()
    стек = [корень]
    while стек:
        адрес = стек.pop()
        if not адрес or адрес in посещено:
            return None
        посещено.add(адрес)
        if len(посещено) > предел:
            return None
        узел = _прочитать_узел(процесс, адрес)
        if узел is None:
            return None
        лево, право, маска, ник, _ = узел
        if маска > 0xFFFF or not ник:
            return None
        if ник in итог:
            return None
        итог[ник] = маска
        if лево:
            стек.append(лево)
        if право:
            стек.append(право)
    return итог


def _найти_заголовок_карты(процесс: ПроцессМеднафена) -> tuple[int, dict[str, int]] | None:
    """Ищет заголовок _Rb_tree рядом с символом PlayersList.

    Символ в этой сборке указывает на 4 байта раньше фактического заголовка,
    поэтому проверяем несколько смещений и принимаем только ту раскладку,
    которая проходит полную валидацию (count == число обойдённых узлов).
    """
    кандидаты = [RVA_РОСТЕР_ЗАГОЛОВОК, RVA_РОСТЕР, RVA_РОСТЕР - 4, RVA_РОСТЕР + 4]
    for rva in кандидаты:
        данные = процесс.байты(rva, 20)
        if not данные or len(данные) < 20:
            continue
        цвет, родитель, лево, право, счёт = struct.unpack("<IIIII", данные)
        if цвет not in (0, 1):
            continue
        if счёт > МАКС_УЗЛОВ:
            continue
        if счёт == 0:
            if родитель == 0:
                return rva, {}
            continue
        if not родитель:
            continue
        ростер = _обойти_дерево(процесс, родитель, счёт + 8)
        if ростер is None or len(ростер) != счёт:
            continue
        # лево/право заголовка должны указывать на крайние узлы дерева
        if not лево or not право:
            continue
        return rva, ростер
    return None


# ---------------------------------------------------------------------------
# Сеть: к какому серверу подключён процесс
# ---------------------------------------------------------------------------

def _порядок_порта(значение: int) -> int:
    return ((значение & 0xFF) << 8) | ((значение >> 8) & 0xFF)


def удалённые_адреса(pid: int) -> list[tuple[str, int]]:
    """TCP-соединения процесса: [(ip, порт)], сначала ESTABLISHED.

    Если соединение на мгновение вышло из ESTABLISHED (переподключение,
    CLOSE_WAIT), адрес всё равно возвращается — но ниже по списку.
    """
    размер = wintypes.ULONG(0)
    IPHLPAPI.GetExtendedTcpTable(None, ctypes.byref(размер), False, AF_INET,
                                 TCP_TABLE_OWNER_PID_ALL, 0)
    if размер.value == 0:
        return []
    буфер = ctypes.create_string_buffer(размер.value)
    код = IPHLPAPI.GetExtendedTcpTable(буфер, ctypes.byref(размер), False, AF_INET,
                                       TCP_TABLE_OWNER_PID_ALL, 0)
    if код != 0:
        return []
    количество = struct.unpack_from("<I", буфер.raw, 0)[0]
    смещение = 4
    найдено: list[tuple[int, str, int]] = []
    for _ in range(количество):
        if смещение + 24 > len(буфер.raw):
            break
        состояние, _, локальный_порт, удалённый, удалённый_порт, владелец = struct.unpack_from(
            "<IIIIII", буфер.raw, смещение
        )
        смещение += 24
        if владелец != pid:
            continue
        порт = _порядок_порта(удалённый_порт)
        if порт == 0:
            continue
        ip = socket.inet_ntoa(struct.pack("<I", удалённый))
        найдено.append((состояние, ip, порт))
    найдено.sort(key=lambda запись: запись[0] != TCP_ESTABLISHED)
    return [(ip, порт) for _, ip, порт in найдено]


# ---------------------------------------------------------------------------
# Опрос одного инстанса
# ---------------------------------------------------------------------------

def опросить(pid: int) -> Инстанс:
    итог = Инстанс(pid=pid)
    try:
        with ПроцессМеднафена(pid) as процесс:
            if not процесс.база:
                итог.ошибки.append("не найден образ mednafen.exe в памяти процесса")
                return итог
            итог.база = процесс.база
            итог.свой_ник = процесс.строка(RVA_СВОЙ_НИК)
            итог.вошёл = (процесс.u32(RVA_ВОШЁЛ) or 0) != 0
            итог.своя_маска = процесс.u32(RVA_СВОЯ_МАСКА) or 0
            итог.всего_портов = процесс.u32(RVA_ВСЕГО_ПОРТОВ) or 0
            итог.свои_порты = процесс.u32(RVA_СВОИХ_ПОРТОВ) or 0

            найдено = _найти_заголовок_карты(процесс)
            if найдено is None:
                # Карта могла измениться прямо во время обхода — пробуем ещё раз.
                for _ in range(2):
                    time.sleep(0.02)
                    найдено = _найти_заголовок_карты(процесс)
                    if найдено is not None:
                        break
            if найдено is None:
                итог.ошибки.append("не удалось разобрать PlayersList (раскладка памяти изменилась?)")
            else:
                итог.ростер = найдено[1]

            адреса = удалённые_адреса(pid)
            if адреса:
                итог.сервер = адреса[0]
    except ОшибкаЧтения as ошибка:
        итог.ошибки.append(str(ошибка))
    return итог


# ---------------------------------------------------------------------------
# Сборка снимка: консенсус по всем инстансам
# ---------------------------------------------------------------------------

def _похожесть_ростеров(а: dict[str, int], б: dict[str, int]) -> float:
    """Коэффициент Жаккара по никам: 1.0 — ростеры совпадают полностью."""
    if not а or not б:
        return 0.0
    ка, кб = set(а), set(б)
    return len(ка & кб) / len(ка | кб)


def _слить_ростеры(инстансы: Sequence[Инстанс]) -> tuple[dict[str, int], list[str]]:
    """Голосование по нику: берём маску, которую подтверждает большинство."""
    предупреждения: list[str] = []
    голоса: dict[str, dict[int, set[int]]] = {}
    for инстанс in инстансы:
        for ник, маска in инстанс.ростер.items():
            голоса.setdefault(ник, {}).setdefault(маска, set()).add(инстанс.pid)

    итог: dict[str, int] = {}
    for ник, варианты in голоса.items():
        if len(варианты) == 1:
            итог[ник] = next(iter(варианты))
            continue
        лучший = max(варианты.items(), key=lambda пара: len(пара[1]))
        итог[ник] = лучший[0]
        разбор = "; ".join(
            f"маска 0x{м:04X} у PID {sorted(pids)}" for м, pids in sorted(варианты.items())
        )
        предупреждения.append(f"расхождение по нику {ник!r}: {разбор}")
    return итог, предупреждения


def _сверить_свой_ник(инстанс: Инстанс, ростер: dict[str, int]) -> list[str]:
    """Свой ник и маска должны совпадать с записью в ростере."""
    беды: list[str] = []
    if not инстанс.вошёл:
        return беды
    if not инстанс.свой_ник:
        беды.append(f"PID {инстанс.pid}: вошёл, но ник не читается")
        return беды
    if not ростер:
        return беды
    if инстанс.свой_ник not in ростер:
        беды.append(f"PID {инстанс.pid}: своего ника {инстанс.свой_ник!r} нет в ростере")
    elif ростер[инстанс.свой_ник] != инстанс.своя_маска:
        беды.append(
            f"PID {инстанс.pid}: маска в ростере 0x{ростер[инстанс.свой_ник]:04X} "
            f"!= своей 0x{инстанс.своя_маска:04X}"
        )
    return беды


def собрать(pid: Iterable[int] | None = None) -> Снимок:
    """Опросить все (или указанные) инстансы и собрать серверы с игроками."""
    цели = list(pid) if pid is not None else пиды_меднафена()
    инстансы = [опросить(п) for п in цели]

    предупреждения: list[str] = []
    for инстанс in инстансы:
        предупреждения.extend(f"PID {инстанс.pid}: {о}" for о in инстанс.ошибки)

    # Группировка по серверам. Главный признак — совпадение ростера: все клиенты
    # одного сервера видят один и тот же список игроков. TCP-адрес (если он есть)
    # используется как дополнительный признак и как источник ip:порт.
    группы: list[list[Инстанс]] = []
    for инстанс in инстансы:
        if not (инстанс.вошёл or инстанс.ростер):
            continue
        for группа in группы:
            совпал_ростер = any(
                _похожесть_ростеров(инстанс.ростер, ч.ростер) >= 0.5 for ч in группа
            )
            совпал_сервер = bool(инстанс.сервер) and any(
                ч.сервер == инстанс.сервер for ч in группа
            )
            if совпал_ростер or совпал_сервер:
                группа.append(инстанс)
                break
        else:
            группы.append([инстанс])

    серверы: list[Сервер] = []
    for участники in группы:
        адреса = [и.сервер for и in участники if и.сервер]
        if адреса:
            (адрес, порт), _ = Counter(адреса).most_common(1)[0]
        else:
            адрес, порт = "неизвестен", 0
            предупреждения.append(
                "адрес сервера не определён (нет ESTABLISHED TCP): PID "
                + ", ".join(str(и.pid) for и in участники)
            )
        ростер, конфликты = _слить_ростеры(участники)
        for инстанс in участники:
            конфликты.extend(_сверить_свой_ник(инстанс, ростер))
        игроки = sorted(
            (Игрок(ник, маска) for ник, маска in ростер.items()),
            key=lambda и: (и.маска == 0, и.контроллеры[:1], и.ник.lower()),
        )
        серверы.append(Сервер(адрес, порт, игроки, [и.pid for и in участники], конфликты))

    серверы.sort(key=lambda с: (-len(с.игроки), с.адрес))

    return Снимок(
        время=datetime.now().isoformat(timespec="seconds"),
        серверы=серверы,
        инстансы=инстансы,
        предупреждения=предупреждения,
    )


# ---------------------------------------------------------------------------
# Вывод
# ---------------------------------------------------------------------------

def _печать_таблицы(снимок: Снимок) -> None:
    if not снимок.инстансы:
        print("mednafen.exe не запущен — игроков нет.")
        return

    for сервер in снимок.серверы:
        if not сервер.игроки:
            print(f"\nСервер {сервер.адрес_строкой} — ростер недоступен "
                  f"(ошибки чтения памяти, инстансов: {len(сервер.инстансы)})")
            for предупреждение in сервер.предупреждения:
                print(f"  ! {предупреждение}")
            continue
        print(f"\nСервер {сервер.адрес_строкой} — игроков: {len(сервер.игроки)}, "
              f"инстансов: {len(сервер.инстансы)}")
        print(f"  {'#':>2}  {'ник':<16} {'контроллер':<12} {'маска':<8} {'PID':>7}  свой")
        print(f"  {'-' * 2}  {'-' * 16} {'-' * 12} {'-' * 8} {'-' * 7}  ----")
        свои = {и.свой_ник: и.pid for и in снимок.инстансы if и.вошёл}
        for номер, игрок in enumerate(сервер.игроки, 1):
            pid = свои.get(игрок.ник)
            print(f"  {номер:>2}  {игрок.ник:<16} {игрок.роль:<12} "
                  f"0x{игрок.маска:04X}   {pid if pid else '—':>7}  {'да' if pid else ''}")

        for предупреждение in сервер.предупреждения:
            print(f"  ! {предупреждение}")

    невошедшие = [и for и in снимок.инстансы if not и.вошёл and not и.ошибки]
    if невошедшие:
        print("\nНе подключены: " + ", ".join(
            f"PID {и.pid}" + (f" ({и.свой_ник})" if и.свой_ник else "") for и in невошедшие
        ))

    if not снимок.серверы:
        print("\nНет ни одного инстанса с подтверждённым подключением к серверу.")

    for предупреждение in снимок.предупреждения:
        print(f"! {предупреждение}")


def _самопроверка(снимок: Снимок) -> int:
    """Проверка инвариантов: то, что должно выполняться всегда."""
    проверки: list[tuple[str, bool, str]] = []

    проверки.append(("найдены процессы", bool(снимок.инстансы),
                     f"{len(снимок.инстансы)} шт."))
    проверки.append(("все инстансы прочитаны",
                     all(и.живой for и in снимок.инстансы),
                     ", ".join(f"PID {и.pid}: {и.ошибки}" for и in снимок.инстансы if not и.живой) or "ok"))

    for сервер in снимок.серверы:
        ники = [и.ник for и in сервер.игроки]
        маски = [и.маска for и in сервер.игроки]
        проверки.append((f"{сервер.адрес_строкой}: ники уникальны",
                         len(ники) == len(set(ники)), f"{len(ники)} записей"))
        проверки.append((f"{сервер.адрес_строкой}: маски не пересекаются",
                         all((a & b) == 0 for i, a in enumerate(маски) for b in маски[i + 1:]),
                         "ok"))
        проверки.append((f"{сервер.адрес_строкой}: нет конфликтов ростера",
                         not сервер.предупреждения,
                         "; ".join(сервер.предупреждения) or "ok"))

    # каждый вошедший инстанс должен видеть себя в ростере со своей маской
    for инстанса in снимок.инстансы:
        if not инстанса.вошёл or not инстанса.свой_ник:
            continue
        сервер = next((с for с in снимок.серверы if инстанса.pid in с.инстансы), None)
        if сервер is None:
            continue
        запись = next((и for и in сервер.игроки if и.ник == инстанса.свой_ник), None)
        проверки.append((
            f"PID {инстанса.pid}: свой ник в ростере",
            запись is not None,
            инстанса.свой_ник,
        ))
        проверки.append((
            f"PID {инстанса.pid}: маска совпадает",
            запись is not None and запись.маска == инстанса.своя_маска,
            f"ростер 0x{запись.маска:04X} / своя 0x{инстанса.своя_маска:04X}" if запись else "—",
        ))

    ширина = max(len(имя) for имя, _, _ in проверки) + 2
    провалов = 0
    for имя, ок, детали in проверки:
        метка = "OK  " if ок else "FAIL"
        if not ок:
            провалов += 1
        print(f"[{метка}] {имя:<{ширина}} {детали}")
    print(f"\nИтог: {len(проверки) - провалов}/{len(проверки)} проверок пройдено.")
    return 0 if провалов == 0 else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _main(argv: Sequence[str] | None = None) -> int:
    парсер = argparse.ArgumentParser(
        description="Определение игроков и занятых контроллеров в netplay Mednafen."
    )
    парсер.add_argument("--json", action="store_true", help="вывести JSON")
    парсер.add_argument("--watch", type=float, metavar="СЕК",
                        help="обновлять каждые N секунд")
    парсер.add_argument("--pid", type=int, action="append",
                        help="опросить только указанный PID (можно несколько раз)")
    парсер.add_argument("--selftest", action="store_true",
                        help="проверить инварианты и вернуть код выхода")
    парсер.add_argument("-v", "--verbose", action="store_true",
                        help="диагностика по каждому инстансу")
    настройки = парсер.parse_args(argv)

    def один_раз() -> int:
        снимок = собрать(настройки.pid)
        if настройки.selftest:
            return _самопроверка(снимок)
        if настройки.json:
            print(json.dumps(снимок.в_json(), ensure_ascii=False, indent=2))
        else:
            _печать_таблицы(снимок)
            if настройки.verbose:
                print("\n--- диагностика ---")
                for инстанс in снимок.инстансы:
                    print(json.dumps(инстанс.в_json(), ensure_ascii=False))
        return 0

    if not настройки.watch:
        return один_раз()

    try:
        while True:
            if not настройки.json and not настройки.selftest:
                print("\033[2J\033[H", end="")
                print(f"Netplay — обновление каждые {настройки.watch:g} с "
                      f"(Ctrl+C для выхода), {datetime.now():%H:%M:%S}")
            код = один_раз()
            if настройки.selftest and код != 0:
                return код
            sys.stdout.flush()
            time.sleep(max(0.2, настройки.watch))
    except KeyboardInterrupt:
        return 0


# ---------------------------------------------------------------------------
# Английские алиасы для будущей программы
# ---------------------------------------------------------------------------

Player = Игрок
Server = Сервер
Snapshot = Снимок
Instance = Инстанс


def snapshot(pids: Iterable[int] | None = None) -> Snapshot:
    return собрать(pids)


def players(pids: Iterable[int] | None = None) -> list[Player]:
    return собрать(pids).игроки()


if __name__ == "__main__":
    sys.exit(_main())
