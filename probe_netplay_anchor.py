#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ВРЕМЕННЫЙ зонд: якорь списка игроков (Connection -> записи {ник, маска порта}).

Ищем, есть ли стабильный указатель на записи игроков, чтобы читать ростер одним
проходом без перебора всей кучи.
"""

from __future__ import annotations

import ctypes
import struct
import sys
from ctypes import wintypes

from probe_netplay_peers import BAZA, НИК_RVA, МАСКА_RVA, ЛВТОВ_RVA, Процесс, пиды

КОННЕКТ_RVA = 0xB1FA00


def записей_рядом(р: Процесс, адрес: int, назад=64, вперёд=96) -> None:
    б = р.сырое(адрес - назад, назад + вперёд)
    if not б:
        print("    (не читается)")
        return
    for смещ in range(0, len(б), 8):
        строка = " ".join(f"{x:02x}" for x in б[смещ:смещ + 8])
        знаменитое = "".join(chr(x) if 32 <= x < 127 else "." for x in б[смещ:смещ + 8])
        а = адрес - назад + смещ
        print(f"    {hex(а)}  {строка}  |{знаменитое}|")


def main() -> int:
    списки = пиды()
    if not списки:
        print("нет процессов")
        return 1
    пид = списки[0]
    р = Процесс(пид)
    ник = р.std_строка(НИК_RVA)
    маска = struct.unpack("<I", р.сырое(BAZA + МАСКА_RVA, 4))[0]
    соединение = struct.unpack("<I", р.сырое(BAZA + КОННЕКТ_RVA, 4))[0]
    print(f"PID {пид} ник={ник!r} маска={hex(маска)} Connection={hex(соединение)}")

    print("\n--- объект Connection, 128 байт ---")
    б = р.сырое(соединение, 128)
    if б:
        for смещ in range(0, 128, 16):
            укаж = struct.unpack_from("<4I", б, смещ)
            печать = "".join(chr(x) if 32 <= x < 127 else "." for x in б[смещ:смещ + 16])
            print(f"  {hex(смещ):>6} " + " ".join(f"{hex(u):>12}" for u in укаж) + f"  |{печать}|")

    print("\n--- записи nik+маска в этом процессе ---")
    for база, размер in р.регионы(48 * 1024 * 1024):
        данные = р.сырое(база, размер)
        if not данные or ник.encode() not in данные:
            continue
        ст = данные.find(ник.encode())
        print(f"  свой ник в регионе {hex(база)} смещение {hex(ст)}")
        записей_рядом(р, база + ст)
    р.закрыть()
    return 0


if __name__ == "__main__":
    sys.exit(main())
