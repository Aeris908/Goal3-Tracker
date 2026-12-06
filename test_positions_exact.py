"""Точный WRAM-декодер и совместимость старого CLI; браузер проверяется отдельно."""

import gzip
import json
import shutil
import struct
import subprocess
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

import pytest

import positions


ROOT = Path(__file__).resolve().parent
STATE = (ROOT / "Mednafen 0.9.48.C0_doom" / "mcs" /
         "Goal 3 NST [T358].a37a0ab0ed1702f5f1ee9cc8ac22da5a.mc0")
AXES = ((0x1880, 0x18A0, 0x18C0),
        (0x18E0, 0x1900, 0x1920),
        (0x1940, 0x1960, 0x1980))
XYZ = (
    (516.0625, 192.0, 0.0),
    (128.00390625, 48.5, 1.25),
    (896.99609375, 336.0, 2.5),
    (-0.00390625, -1.5, -2.75),
    (-32768.0, 32767.99609375, -128.125),
    (1000.25, 400.75, 256.5),
    (64.125, -20.25, 12.875),
    (700.75, 280.125, 24.0625),
    (255.99609375, 256.00390625, 0.00390625),
    (-256.00390625, -255.99609375, -32768.0),
    (333.5, 222.25, 111.125),
    (800.875, 320.625, 48.375),
    (528.0, 193.0, 7.00390625),
)


def _read_mednafen(path):
    """Разобрать контейнер/секции/поля, а не искать подписи внутри RAM."""
    data = gzip.decompress(path.read_bytes())
    assert data[:8] == b"MDFNSVST"
    assert struct.unpack_from("<I", data, 20)[0] == len(data)
    width, height = struct.unpack_from("<II", data, 24)
    offset = 32 + width * height * 3  # RGB-превью в заголовке состояния.
    sections = {}
    while offset < len(data):
        assert offset + 36 <= len(data)
        name = data[offset:offset + 32].split(b"\0", 1)[0].decode("ascii")
        size = struct.unpack_from("<I", data, offset + 32)[0]
        offset += 36
        end = offset + size
        assert end <= len(data)
        fields = {}
        while offset < end:
            name_size = data[offset]
            offset += 1
            assert offset + name_size + 4 <= end
            field = data[offset:offset + name_size].decode("ascii")
            offset += name_size
            field_size = struct.unpack_from("<I", data, offset)[0]
            offset += 4
            assert offset + field_size <= end
            # Некоторые секции (например, PPU) повторяют имена полей.
            fields.setdefault(field, []).append(data[offset:offset + field_size])
            offset += field_size
        assert name not in sections
        sections[name] = fields
    assert offset == len(data)
    ram_fields, wram_fields = sections["CPU"]["RAM"], sections["MAPR"]["WRAM"]
    assert len(ram_fields) == len(wram_fields) == 1
    ram, wram = ram_fields[0], wram_fields[0]
    assert len(ram) == len(wram) == 8192
    return wram, ram


def _wram(points):
    data = bytearray(b"\xa5" * 8192)  # Другие объекты/поля не должны влиять.
    for i, point in enumerate(points):
        for value, offsets in zip(point, AXES):
            fixed = int(value * 256) & 0xFFFFFF
            for shift, offset in enumerate(offsets):
                data[offset + i] = (fixed >> (shift * 8)) & 0xFF
    return bytes(data)


def _xyz(point):
    return point["x"], point["y"], point["z"]


def test_real_mc0_exact_coordinates_and_all_coincident_players():
    wram, ram = _read_mednafen(STATE)
    state = positions.точные_позиции(wram, ram)
    assert state["доступна"] is True
    assert state["источник"] == "WRAM"
    assert state["фаза"] == ram[0x5C]
    players = state["игроки"]
    assert len(players) == 12
    assert [p["объект"] for p in players] == list(range(12))
    assert _xyz(players[0]) == (516.0625, 192.0, 0.0)
    assert state["мяч"] == {"x": 528.0, "y": 193.0, "z": 0.0}
    assert max(Counter(_xyz(p) for p in players).values()) == 10


def test_separate_arrays_stride_one_signed_fixed_point_without_rounding():
    ram = bytearray(8192)
    ram[0x5C] = 0x7E  # Фаза передаётся, не фильтрует валидные координаты.
    state = positions.точные_позиции(_wram(XYZ), bytes(ram))
    assert state == {
        "доступна": True,
        "источник": "WRAM",
        "фаза": 0x7E,
        "игроки": [
            {"объект": i, "команда": i % 2 + 1, "слот": i // 2,
             "x": x, "y": y, "z": z}
            for i, (x, y, z) in enumerate(XYZ[:12])
        ],
        "мяч": {"x": 528.0, "y": 193.0, "z": 7.00390625},
    }
    assert all(type(p[axis]) is float for p in state["игроки"] + [state["мяч"]]
               for axis in ("x", "y", "z"))


@pytest.mark.parametrize("wram_size,ram_size", [
    (0, 8192), (8191, 8192), (8192, 0), (8192, 8191),
    (8193, 8192), (8192, 8193),
])
def test_invalid_block_lengths_are_unavailable(wram_size, ram_size):
    state = positions.точные_позиции(bytes(wram_size), bytes(ram_size))
    assert state["доступна"] is False
    assert state["игроки"] == []
    assert state["мяч"] is None
    assert isinstance(state["ошибка"], str) and state["ошибка"]


def test_zero_coordinates_wait_for_match_not_camera_estimates():
    state = positions.точные_позиции(_wram([(0, 0, 0)] * 13), b"\xff" * 8192)
    assert state["доступна"] is False
    assert state["игроки"] == []
    assert state["мяч"] is None
    assert "матч" in state["ошибка"].lower()


@pytest.mark.parametrize("object_id,axis", [(0, 0), (11, 1), (12, 2)])
def test_single_nonzero_component_is_not_discarded(object_id, axis):
    points = [[0, 0, 0] for _ in range(13)]
    points[object_id][axis] = -0.00390625
    state = positions.точные_позиции(_wram(points), bytes(8192))
    assert state["доступна"] is True
    assert len(state["игроки"]) == 12
    assert state["мяч"] is not None


def test_cpu_ram_changes_including_camera_cannot_move_objects():
    wram = _wram(XYZ)
    ram = bytearray(8192)
    before = positions.точные_позиции(wram, bytes(ram))
    ram[:] = b"\xff" * 8192
    ram[0x5C] = 0
    assert positions.точные_позиции(wram, bytes(ram)) == before


def test_legacy_offline_cli_still_replays_ram_deltas(tmp_path):
    source = tmp_path / "old.jsonl"
    output = tmp_path / "old.html"
    source.write_text("\n".join(json.dumps({"т": i / 10, "д": {"00ec": 64}})
                                for i in range(5)), encoding="utf-8")
    assert positions.главная(["--deltas", str(source), "--out", str(output)]) == 0
    html = output.read_text(encoding="utf-8")
    assert "const REPLAY = true;" in html
    data = json.loads(html.split("const D = ", 1)[1].split(";", 1)[0])
    assert len(data) == 1
    assert data[0]["t"] == 0.4
    assert len(data[0]["p"]) == 12
    assert "positions_state.json" not in html


def test_legacy_live_cli_passes_argparse_pid(monkeypatch, tmp_path):
    calls = []

    def live(output, pid, rate):
        calls.append((output, pid, rate))
        return 23

    # Не подключаться к эмулятору: проверяется только реальный разбор argv.
    monkeypatch.setattr(positions, "живой", live)
    output = tmp_path / "live.html"
    result = positions.главная(["--live", "--pid", "123", "--rate", "7",
                                "--out", str(output)])
    assert result == 23
    assert calls == [(output, 123, 7.0)]


class _Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.scripts = []
        self.in_script = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag == "script":
            self.in_script = True
            self.scripts.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_script:
            self.scripts[-1] += data


def test_exact_html_is_standalone_accessible_document():
    page = _Page(positions.точная_карта_html())
    assert any(tag == "html" and attrs.get("lang") == "ru" for tag, attrs in page.tags)
    assert any(tag == "meta" and attrs.get("name") == "viewport"
               for tag, attrs in page.tags)
    assert any(tag == "svg" and (attrs.get("aria-label") or attrs.get("aria-labelledby"))
               for tag, attrs in page.tags)
    assert any(attrs.get("role") == "status" for _, attrs in page.tags)
    ids = [attrs["id"] for _, attrs in page.tags if "id" in attrs]
    assert len(ids) == len(set(ids))
    assert not any(tag == "script" and "src" in attrs for tag, attrs in page.tags)
    assert not any(tag == "link" and attrs.get("rel") == "stylesheet"
                   for tag, attrs in page.tags)
    assert len(page.scripts) == 1 and page.scripts[0].strip()


def test_exact_html_javascript_syntax():
    page = _Page(positions.точная_карта_html())
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node не установлен; синтаксис JS проверяется в браузере")
    result = subprocess.run([node, "--check"], input="\n".join(page.scripts),
                            text=True, encoding="utf-8", capture_output=True)
    assert result.returncode == 0, result.stderr
