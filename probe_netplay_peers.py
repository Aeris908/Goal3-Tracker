#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ВРЕМЕННЫЙ зонд: видит ли локальный mednafen.exe ники СОСЕДЕЙ по netplay.

Ключевой вопрос для игры через интернет: если чужие ники лежат в памяти нашего
процесса — ростер можно снять с одного инстанса. Если нет — придётся читать каждый
инстанс (или сервер).

Читает только свою же задачу:regions через 64-битный MEMORY_BASIC_INFORMATION
(48 байт; для WOW64-цели поля адресов всё равно приходят 32-битными значениями).
"""

from __future__ import annotations

import ctypes
import re
import struct
import sys
from ctypes import wintypes

К = ctypes.WinDLL("kernel32", use_last_error=True)
К.OpenProcess.restype = wintypes.HANDLE
К.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
К.CloseHandle.argtypes = [wintypes.HANDLE]
К.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
К.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
К.Process32FirstW.restype = wintypes.BOOL
К.Process32NextW.restype = wintypes.BOOL
К.VirtualQueryEx.restype = ctypes.c_size_t
К.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
К.ReadProcessMemory.restype = wintypes.BOOL
К.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]

BAZA = 0x400000
НИК_RVA, СПИСОК_RVA, МАСКА_RVA, ЛВТОВ_RVA = 0xB1F9D0, 0xB1F9E8, 0xB1F9C8, 0xB1F9A0
ПОТОК_IN_RVA, ПОТОК_OUT_RVA = 0xB1F804, 0xB1F800
ЗАЩИТЫ = {0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x64, 0x68, 0x80, 0x04 | 0x80}


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wintypes.DWORD), ("_пад0", wintypes.DWORD),
                ("RegionSize", ctypes.c_size_t), ("State", wintypes.DWORD),
                ("Protect", wintypes.DWORD), ("Type", wintypes.DWORD), ("_пад1", wintypes.DWORD)]


class ЗаписьПроцесса(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


def пиды() -> list[int]:
    сняок = К.CreateToolhelp32Snapshot(0x2, 0)
    out, з = [], ЗаписьПроцесса()
    з.dwSize = ctypes.sizeof(з)
    if К.Process32FirstW(сняок, ctypes.byref(з)):
        while True:
            if з.szExeFile.lower() == "mednafen.exe":
                out.append(з.th32ProcessID)
            з.dwSize = ctypes.sizeof(з)
            if not К.Process32NextW(сняок, ctypes.byref(з)):
                break
    К.CloseHandle(сняок)
    return out


class Процесс:
    def __init__(self, пид: int):
        self.пид = пид
        self.h = К.OpenProcess(0x410, False, пид)
        if not self.h:
            raise OSError(f"OpenProcess: {ctypes.get_last_error()}")

    def регионы(self, максимум=48 * 1024 * 1024):
        а, out = 0, []
        while а < 0x7FFF0000:
            сведения = MBI()
            if not К.VirtualQueryEx(self.h, ctypes.c_void_p(а), ctypes.byref(сведения),
                                    ctypes.sizeof(сведения)):
                break
            база = сведения.BaseAddress or 0
            размер = сведения.RegionSize or 0x1000
            if (сведения.State == 0x1000 and not (сведения.Protect & 0x100)
                    and (сведения.Protect & 0xFF) in ЗАЩИТЫ and 0 < размер <= максимум):
                out.append((база, размер))
            а = база + размер
        return out

    def сырое(self, адрес: int, размер: int) -> bytes | None:
        буф = ctypes.create_string_buffer(размер)
        прочитано = ctypes.c_size_t()
        if not К.ReadProcessMemory(self.h, ctypes.c_void_p(адрес), буф, размер,
                                   ctypes.byref(прочитано)):
            return None
        return буф.raw[:прочитано.value]

    def std_строка(self, rva: int) -> str:
        голова = self.сырое(BAZA + rva, 24)
        if not голова or len(голова) < 24:
            return ""
        указатель, длина = struct.unpack_from("<II", голова, 0)
        if длина == 0:
            return ""
        if указатель == BAZA + rva + 8:
            return голова[8:8 + длина].decode("latin1")
        данные = self.сырое(указатель, min(длина, 8192))
        return данные.decode("latin1") if данные else ""

    def закрыть(self):
        К.CloseHandle(self.h)


def контекст(р: Процесс, адрес: int, ширина=48) -> str:
    б = р.сырое(адрес - 8, ширина + 8)
    return б.hex() if б else "?"


def main() -> int:
    списки = пиды()
    print("меднафен PID:", списки)
    процессы, ники = {}, {}
    for пид in списки:
        try:
            р = Процесс(пид)
        except OSError as ошибка:
            print(f"PID {пид}: {ошибка}")
            continue
        процессы[пид] = р
        ники[пид] = р.std_строка(НИК_RVA)
        маска = р.сырое(BAZA + МАСКА_RVA, 4)
        лвтоб = р.сырое(BAZA + ЛВТОВ_RVA, 16)
        print(f"PID {пид:6d} ник={ники[пид]!r:12s} маска={struct.unpack('<I', маска)[0] if маска else '?':>4} "
              f"LVtoV[0]={лвтоб[0] if лвтоб else '?'} PlayersList={р.std_строка(СПИСОК_RVA)!r}")

    уникальные = sorted({н for н in ники.values() if н})
    print("\nники в сессии:", уникальные)

    print("\n=== поиск ВСЕХ ников в каждом процессе ===")
    for чей, р in процессы.items():
        попадания: dict[str, int] = {}
        for база, размер in р.регионы():
            данные = р.сырое(база, размер)
            if not данные:
                continue
            for ник in уникальные:
                метка = ник.encode("latin1")
                ст = данные.find(метка)
                while ст != -1:
                    if ник not in попадания:
                        попадания[ник] = база + ст
                    ст = данные.find(метка, ст + 1)
        чужие = sorted(н for н in попадания if н != ники.get(чей))
        свои = sorted(н for н in попадания if н == ники.get(чей))
        print(f"\nPID {чей} ({ники.get(чей)!r}): найдено {len(попадания)} ников, "
              f"свой={len(свои)} чужих={len(чужие)}")
        for ник, адрес in sorted(попадания.items(), key=lambda x: x[1]):
            пометка = "СВОЙ" if ник == ники.get(чей) else "ЧУЖОЙ"
            print(f"   {пометка} {ник!r:12s} @ {hex(адрес)}  окрестность: {контекст(р, адрес)[:72]}")

    print("\n=== входящий/исходящий потоки (первые 256 байт буферов) ===")
    for пид, р in процессы.items():
        for имя, rva in (("IN", ПОТОК_IN_RVA), ("OUT", ПОТОК_OUT_RVA)):
            указатель = р.сырое(BAZA + rva, 4)
            if not указатель:
                continue
            адрес = struct.unpack("<I", указатель)[0]
            б = р.сырое(адрес, 256)
            if not б:
                print(f"PID {пид} {имя}: буфер не читается")
                continue
            печати = [x.decode("latin1") for x in re.findall(rb"[ -~]{4,}", б)]
            print(f"PID {пид} {имя} @ {hex(адрес)}: {печати[:6]}")

    for р in процессы.values():
        р.закрыть()
    return 0


if __name__ == "__main__":
    sys.exit(main())
