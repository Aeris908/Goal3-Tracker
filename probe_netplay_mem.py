#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ВРЕМЕННЫЙ зонд (спайк): читает netplay-переменные из запущенных mednafen.exe.

Только чтение (ReadProcessMemory). Адреса — RVA из COFF-таблицы символов exe,
база подтверждается MZ/PE-заголовком в 0x400000 (ASLR в этой сборке выключен).
"""

from __future__ import annotations

import ctypes
import struct
import sys
from ctypes import wintypes

К = ctypes.WinDLL("kernel32", use_last_error=True)
К.OpenProcess.restype = wintypes.HANDLE
К.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
К.CloseHandle.argtypes = [wintypes.HANDLE]
К.ReadProcessMemory.restype = wintypes.BOOL
К.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
К.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
К.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
К.Process32FirstW.restype = wintypes.BOOL
К.Process32NextW.restype = wintypes.BOOL

ОПРОС_И_ЧТЕНИЕ = 0x0400 | 0x0010
БАЗА_ПО_УМОЛЧАНИЮ = 0x400000


class ЗаписьПроцесса(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


def пиды_меднафена() -> list[int]:
    снимок = К.CreateToolhelp32Snapshot(0x2, 0)
    результат, запись = [], ЗаписьПроцесса()
    запись.dwSize = ctypes.sizeof(запись)
    if К.Process32FirstW(снимок, ctypes.byref(запись)):
        while True:
            if запись.szExeFile.lower() == "mednafen.exe":
                результат.append(запись.th32ProcessID)
            запись.dwSize = ctypes.sizeof(запись)
            if not К.Process32NextW(снимок, ctypes.byref(запись)):
                break
    К.CloseHandle(снимок)
    return результат


class Процесс:
    def __init__(self, пид: int):
        self.пид = пид
        self.h = К.OpenProcess(ОПРОС_И_ЧТЕНИЕ, False, пид)
        if not self.h:
            raise OSError(f"OpenProcess: {ctypes.get_last_error()}")
        self.база = self.проверить_базу()

    def проверить_базу(self) -> int:
        за = self.сырое(БАЗА_ПО_УМОЛЧАНИЮ, 0x110)
        if not за or за[:2] != b"MZ":
            return 0
        шаг = struct.unpack_from("<I", за, 0x3C)[0]
        if за[шаг:шаг + 2] != b"PE":
            return 0
        образ = struct.unpack_from("<I", за, шаг + 24 + 28)[0]
        return БАЗА_ПО_УМОЛЧАНИЮ if образ == БАЗА_ПО_УМОЛЧАНИЮ else 0

    def сырое(self, адрес: int, размер: int) -> bytes | None:
        буф = ctypes.create_string_buffer(размер)
        прочитано = ctypes.c_size_t()
        if not К.ReadProcessMemory(self.h, ctypes.c_void_p(адрес), буф, размер,
                                   ctypes.byref(прочитано)):
            return None
        return буф.raw[:прочитано.value]

    def по_rva(self, rva: int, размер: int) -> bytes | None:
        return self.сырое(self.база + rva, размер)

    def у32(self, rva: int) -> int | None:
        б = self.по_rva(rva, 4)
        return struct.unpack("<I", б)[0] if б and len(б) == 4 else None

    def std_строка(self, rva: int) -> str:
        """libstdc++ std::string (32 бита, cxx11 ABI): ptr(4) + len(4) + SSO[16]."""
        голова = self.по_rva(rva, 24)
        if not голова or len(голова) < 24:
            return "<не прочиталось>"
        указатель, длина = struct.unpack_from("<II", голова, 0)
        если_sso = указатель == self.база + rva + 8
        if длина == 0:
            return "пусто"
        данные = голова[8:8 + длина] if если_sso else (self.сырое(указатель, min(длина, 8192)) or b"")
        return f"len={длина} {данные.decode('utf-8', errors='replace')!r}"

    def закрыть(self) -> None:
        if self.h:
            К.CloseHandle(self.h)


RVA = {
    "MDFNnetplay": 0xB1F7E0,
    "outgoing_buffer": 0xB1F800,
    "incoming_buffer": 0xB1F804,
    "PostEmulatePortData": 0xB1F820,
    "PreNPPortDataPortData": 0xB1F8E0,
    "PortLVtoVMap": 0xB1F9A0,
    "PortVtoLVMap": 0xB1F9B0,
    "TotalInputStateSize": 0xB1F9C0,
    "LocalInputStateSize": 0xB1F9C4,
    "LocalPlayersMask": 0xB1F9C8,
    "Joined": 0xB1F9CC,
    "OurNick": 0xB1F9D0,
    "PlayersList": 0xB1F9E8,
    "Connection": 0xB1FA00,
    "MDFNDnetplay": 0x3B36000,
    "NetConsole": 0x3B36020,
    "LineFIFO": 0x3B36060,
    "RemoteOn": 0x3B34FB0,
}


def показать(р: Процесс) -> None:
    print(f"\n=== PID {р.пид}  база={hex(р.база)} ===")
    for имя in ("OurNick", "PlayersList"):
        print(f"  {имя:22s} {hex(RVA[имя])}  {р.std_строка(RVA[имя])}")
    for имя in ("TotalInputStateSize", "LocalInputStateSize", "LocalPlayersMask",
                "Joined", "RemoteOn", "Connection", "outgoing_buffer", "incoming_buffer"):
        в = р.у32(RVA[имя])
        print(f"  {имя:22s} {hex(RVA[имя])}  = {в}  ({hex(в) if в is not None else '?'})")
    for имя in ("PortLVtoVMap", "PortVtoLVMap"):
        б = р.по_rva(RVA[имя], 16)
        слова = struct.unpack("<4I", б) if б and len(б) == 16 else None
        print(f"  {имя:22s} {hex(RVA[имя])}  dword={слова}  byte={tuple(б) if б else None}")
    б = р.по_rva(RVA["MDFNnetplay"], 4 * 16)
    if б:
        print("  MDFNnetplay[]      =", [hex(x) if x else 0 for x in struct.unpack("<16I", б)])
    б = р.по_rva(RVA["MDFNDnetplay"], 0x20)
    print("  MDFNDnetplay raw   =", б.hex() if б else None)


def дамп_кластера(р: Процесс, начало: int, конец: int, заголовок: str) -> None:
    б = р.по_rva(начало, конец - начало)
    print(f"\n--- {заголовок} RVA {hex(начало)}..{hex(конец)} (PID {р.пид}) ---")
    if not б:
        print("  не прочиталось")
        return
    метки = sorted((v, k) for k, v in RVA.items() if начало <= v < конец)
    for смещение in range(0, len(б), 16):
        рва = начало + смещение
        имя = next((k for v, k in метки if v == рва), "")
        байты = " ".join(f"{x:02x}" for x in б[смещение:смещение + 16])
        пикто = "".join(chr(x) if 32 <= x < 127 else "." for x in б[смещение:смещение + 16])
        print(f"{hex(рва):>10}  {байты}  |{пикто}|  {имя}")


def main() -> int:
    пиды = пиды_меднафена()
    print("mednafen.exe PID:", пиды)
    открытые: list[Процесс] = []
    for пид in пиды:
        try:
            р = Процесс(пид)
        except OSError as ошибка:
            print(f"PID {пид}: {ошибка}")
            continue
        if not р.база:
            print(f"PID {пид}: база 0x400000 не подтверждена")
            р.закрыть()
            continue
        открытые.append(р)
    for р in открытые:
        показать(р)
    if открытые:
        дамп_кластера(открытые[0], 0xB1F7C0, 0xB1FA80, "кластер netplay-статиков")
        дамп_кластера(открытые[0], 0x3B35F80, 0x3B36180, "драйверы + консоль")
    for р in открытые:
        р.закрыть()
    return 0


if __name__ == "__main__":
    sys.exit(main())
