import copy
import struct
from pathlib import Path

import pytest

from run_tracker import ОбнаружительОЗУ, Подключение, ТаблицаСимволов


EXE = Path(__file__).resolve().parent / "Mednafen 0.9.48.C0_doom" / "mednafen.exe"
MD5 = "39bcb622bdfd0c67358546759b74c1f8"
MODULE = 0x12000000
WRAM = MODULE + 0x0101F080
SIZE = MODULE + 0x0101D060
HANDLER = MODULE + 0x00133030
FIRST = MODULE + 0x00F00E60 + 4 * 0x7880
LAST = MODULE + 0x00F00E60 + 4 * 0x799F
RAM = 0x16000000
FRAME = bytes(range(256)) * 32


class ReadMemory:
    def __init__(self):
        self.blocks = {
            WRAM: FRAME,
            SIZE: struct.pack("<I", 8192),
            FIRST: struct.pack("<I", HANDLER),
            LAST: struct.pack("<I", HANDLER),
            HANDLER: b"\x0f\xb6\x81" + struct.pack("<I", WRAM - 0x6000) + b"\xc3",
            RAM: b"\xff" * 8192,
        }
        self.reads = []

    def read_bytes(self, address, size):
        self.reads.append((address, size))
        block = self.blocks[address]
        if isinstance(block, Exception):
            raise block
        return block[:size]


@pytest.fixture(scope="module")
def symbols():
    table = ТаблицаСимволов(EXE)
    assert table.отпечаток == MD5
    return table


@pytest.fixture
def connection(symbols):
    connection = Подключение()
    memory = ReadMemory()
    connection.память = memory
    connection.база = RAM
    # Готовое состояние после обнаружения, без обращения к реальному процессу.
    detector = ОбнаружительОЗУ.__new__(ОбнаружительОЗУ)
    detector.подключение = connection
    detector.память = memory
    detector.таблица = copy.copy(symbols)
    detector.база_модуля = MODULE
    detector.размер_модуля = 0x02000000
    detector.путь_exe = EXE
    connection.обнаружитель = detector
    yield connection
    assert not connection._остановка.is_set()
    assert connection.база == RAM
    assert all(address != RAM for address, _ in memory.reads)


def test_reads_full_wram_at_relocated_module_base(connection):
    frame = connection.прочитать_wram()
    assert isinstance(frame, bytes)
    assert len(frame) == 0x2000
    assert frame == FRAME


def test_wram_does_not_depend_on_ambiguous_coff_names(connection):
    connection.обнаружитель.таблица.символы = {}
    assert connection.прочитать_wram() == FRAME


@pytest.mark.parametrize("fingerprint", ["0" * 32, "", None])
def test_rejects_unknown_exe_before_memory_access(connection, fingerprint):
    connection.обнаружитель.таблица.отпечаток = fingerprint
    with pytest.raises(RuntimeError, match="EXE|сборк"):
        connection.прочитать_wram()
    assert connection.память.reads == []


@pytest.mark.parametrize("missing", ["память", "обнаружитель", "таблица"])
def test_rejects_missing_connection_metadata(connection, missing):
    memory = connection.память
    if missing == "таблица":
        connection.обнаружитель.таблица = None
    else:
        setattr(connection, missing, None)
    with pytest.raises(RuntimeError, match="подключен|обнаруж|EXE|сборк"):
        connection.прочитать_wram()
    assert memory.reads == []
    connection.память = memory


@pytest.mark.parametrize(
    "base, size",
    [
        (None, 0x02000000),
        (0, 0x02000000),
        (-1, 0x02000000),
        (0x00400000, None),
        (MODULE, None),
        (MODULE, 0),
        (MODULE, 0x0102107F),
        (0xFF000000, 0x02000000),
    ],
)
def test_rejects_untrusted_module_without_imagebase_fallback(connection, base, size):
    connection.обнаружитель.база_модуля = base
    connection.обнаружитель.размер_модуля = size
    with pytest.raises(RuntimeError, match="баз|модул"):
        connection.прочитать_wram()
    assert connection.память.reads == []


@pytest.mark.parametrize("size", [0, 2048, 8191, 8193, 65536, 0xFFFFFFFF])
def test_rejects_wrong_live_wram_size(connection, size):
    connection.память.blocks[SIZE] = struct.pack("<I", size)
    with pytest.raises(RuntimeError, match="размер|WRAMSize"):
        connection.прочитать_wram()
    assert (WRAM, 8192) not in connection.память.reads


@pytest.mark.parametrize("endpoint", [FIRST, LAST])
def test_rechecks_both_live_handlers_on_each_read(connection, endpoint):
    assert connection.прочитать_wram() == FRAME
    connection.память.blocks[endpoint] = struct.pack("<I", HANDLER + 1)
    with pytest.raises(RuntimeError, match="обработчик|ARead"):
        connection.прочитать_wram()


def test_rechecks_live_size_after_success(connection):
    assert connection.прочитать_wram() == FRAME
    connection.память.blocks[SIZE] = struct.pack("<I", 0)
    with pytest.raises(RuntimeError, match="размер|WRAMSize"):
        connection.прочитать_wram()


@pytest.mark.parametrize("offset", [0, 3, 7])
def test_rejects_wrong_native_handler_code_or_wram_displacement(connection, offset):
    code = bytearray(connection.память.blocks[HANDLER])
    code[offset] ^= 1
    connection.память.blocks[HANDLER] = bytes(code)
    with pytest.raises(RuntimeError, match="обработчик|MAWRAM"):
        connection.прочитать_wram()


@pytest.mark.parametrize("address", [SIZE, FIRST, LAST, HANDLER, WRAM])
def test_rejects_short_reads(connection, address):
    connection.память.blocks[address] = connection.память.blocks[address][:-1]
    with pytest.raises(RuntimeError, match="чтени"):
        connection.прочитать_wram()


@pytest.mark.parametrize("address", [SIZE, FIRST, LAST, HANDLER, WRAM])
def test_wraps_external_memory_errors(connection, address):
    connection.память.blocks[address] = OSError("Память недоступна")
    with pytest.raises(RuntimeError, match="чтени|прочитать") as error:
        connection.прочитать_wram()
    assert isinstance(error.value.__cause__, OSError)
