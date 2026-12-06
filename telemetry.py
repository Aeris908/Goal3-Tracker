"""Versioned RAM/WRAM records shared by live recording and offline playback."""
from __future__ import annotations

FORMAT_VERSION = 2
SIZE = 8192


class FrameDecoder:
    def __init__(self):
        self.ram = bytearray(SIZE)
        self.wram = None
        self.last_time = None

    @staticmethod
    def _apply(block, record):
        if record.get("п") not in ("полный", "дельта"):
            raise ValueError("Неизвестный тип снимка")
        changes = record.get("д", {})
        if not isinstance(changes, dict):
            raise ValueError("Дельты должны быть словарём")
        result = bytearray(SIZE) if record["п"] == "полный" else bytearray(block)
        for key, value in changes.items():
            address = int(key, 16)
            if not 0 <= address < SIZE or type(value) is not int or not 0 <= value <= 255:
                raise ValueError("Адрес или значение вне диапазона RAM")
            result[address] = value
        return result

    def decode(self, record):
        if record.get("формат", 1) not in (1, FORMAT_VERSION):
            raise ValueError("Неподдерживаемая версия записи")
        stamp = float(record.get("т", 0))
        import math
        if not math.isfinite(stamp) or stamp < 0:
            raise ValueError("Некорректное время снимка")
        if self.last_time is not None and stamp < self.last_time:
            raise ValueError("Время уменьшилось: независимые сессии нельзя склеивать")
        # Старые CPU RAM записи могли содержать только время и дельты.
        # У WRAM и версионного формата тип снимка остаётся обязательным.
        if "п" not in record and record.get("формат", 1) == 1:
            record = {**record, "п": "дельта"}
        ram = self._apply(self.ram, record)
        raw = record.get("wram")
        wram = None
        if raw is not None:
            if not isinstance(raw, dict):
                raise ValueError("Некорректный блок WRAM")
            if self.wram is None and raw.get("п") != "полный":
                raise ValueError("После разрыва WRAM нужен полный снимок")
            wram = self._apply(self.wram or bytearray(SIZE), raw)
        self.ram, self.wram, self.last_time = ram, wram, stamp
        return bytes(ram), bytes(wram) if wram is not None else None, stamp


class FrameEncoder:
    def __init__(self, checkpoint_seconds=10):
        self.ram = self.wram = None
        self.last_full = float("-inf")
        self.interval = checkpoint_seconds

    @staticmethod
    def _block(data, previous, full):
        return {"п": "полный" if full else "дельта", "д": {
            hex(i): value for i, value in enumerate(data)
            if (value != 0 if full else value != previous[i])}}

    def encode(self, ram, wram, stamp, number):
        full = self.ram is None or stamp - self.last_full >= self.interval
        record = {"формат": FORMAT_VERSION, "т": round(stamp, 3), "к": number,
                  **self._block(ram, self.ram, full)}
        record["wram"] = (self._block(wram, self.wram, full or self.wram is None)
                           if wram is not None else None)
        self.ram, self.wram = bytes(ram), bytes(wram) if wram is not None else None
        if full:
            self.last_full = stamp
        return record
