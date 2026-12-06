"""Проверки транспорта, живого состояния и записи WRAM без эмулятора."""

import io
import json
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from pathlib import Path

import pytest

import goal4
from test_positions_exact import STATE, _read_mednafen, _Page


class ПамятьМатча:
    def __init__(self):
        self.wram, self.ram = _read_mednafen(STATE)
        self.ошибка = False
        self.чтений = 0

    def прочитать_wram(self):
        if self.ошибка:
            raise RuntimeError("WRAM недоступна")
        return self.wram

    def прочитать_кадр(self):
        self.чтений += 1
        return self.ram

    def процесс_жив(self):
        return self.чтений < 3


@pytest.fixture
def монитор(tmp_path):
    настройки = goal4._разобрать_аргументы([
        "--export", str(tmp_path), "--no-netplay", "--plain", "--no-html",
        "--record", "--rate", "100", "--team1", "Первая", "--team2", "Вторая",
    ])
    настройки.stop_file = None
    return goal4.ЖивойМонитор(ПамятьМатча(), goal4.СостояниеМатча(), настройки)


def test_loopback_server_serves_only_live_files_and_stops(tmp_path):
    (tmp_path / "live.html").write_text("<p>Матч</p>", encoding="utf-8")
    (tmp_path / "positions_state.json").write_text('{"статус":"живой"}', encoding="utf-8")
    (tmp_path / "secret.txt").write_text("не выдавать", encoding="utf-8")
    assert hasattr(goal4, "СерверКарты"), "Локальный сервер ещё не реализован"
    server = goal4.СерверКарты(tmp_path)
    url = server.запустить()
    try:
        assert url.startswith("http://127.0.0.1:")
        with urlopen(url, timeout=2) as response:
            assert response.read().decode("utf-8") == "<p>Матч</p>"
        with urlopen(url + "positions_state.json?fresh=1", timeout=2) as response:
            assert json.load(response) == {"статус": "живой"}
            assert response.headers["Cache-Control"] == "no-store"
            assert response.headers["X-Content-Type-Options"] == "nosniff"
        with pytest.raises(HTTPError) as error:
            urlopen(Request(url, headers={"Host": "attacker.invalid"}), timeout=2)
        assert error.value.code == 403
        for path in ("secret.txt", "../teams.json", "%2e%2e/teams.json", "dist/", "positions_live.html"):
            with pytest.raises(HTTPError) as error:
                urlopen(url + path, timeout=2)
            assert error.value.code == 404
    finally:
        server.остановить()
    with pytest.raises((URLError, OSError)):
        urlopen(url, timeout=0.3)


def test_monitor_publishes_real_coordinates_current_pads_and_recovers(монитор, monkeypatch):
    assert hasattr(монитор, "_обновить_карту"), "Карта ещё не подключена"
    monkeypatch.setattr(goal4, "ПАДЫ", {1: [11, 3, 5, 7, 9, 1], 2: [12, 4, 6, 8, 10, 2]})
    monkeypatch.setattr(goal4, "ТЕКУЩИЕ_ВРАТАРИ", {1: None, 2: None})
    монитор._обновить_карту(монитор.подкл.ram, 1.25)
    state = монитор.карта
    assert len(state["игроки"]) == 12
    assert state["игроки"][0]["x"] == 516.0625
    assert state["мяч"] == {"x": 528.0, "y": 193.0, "z": 0.0}
    assert state["команды"] == ["Первая", "Вторая"]
    assert state["игроки"][0]["пад"] == 11
    monkeypatch.setitem(goal4.ТЕКУЩИЕ_ВРАТАРИ, 1, 0)
    монитор._обновить_карту(монитор.подкл.ram, 1.25)
    assert монитор.карта["игроки"][0]["пад"] == 3
    state = монитор.карта
    assert state["т"] == 1.25
    assert abs(state["обновлено"] - time.time()) < 2
    монитор._сохранить_карту()
    assert json.loads((монитор.н.export / "positions_state.json").read_text(encoding="utf-8")) == state
    монитор.подкл.ошибка = True
    монитор._обновить_карту(монитор.подкл.ram, 2)
    assert монитор.карта["доступна"] is False
    assert монитор.карта["игроки"] == []
    assert монитор.карта["мяч"] is None
    assert "WRAM недоступна" in монитор.карта["ошибка"]
    монитор.подкл.ошибка = False
    монитор._обновить_карту(монитор.подкл.ram, 3)
    assert монитор.карта["доступна"] is True


def test_wram_recording_full_delta_gap_and_resumption(монитор):
    assert hasattr(монитор, "_обновить_карту"), "Запись WRAM ещё не реализована"
    output = io.StringIO()
    монитор._журнал_дельт = output
    for t in range(4):
        if t == 1:
            changed = bytearray(монитор.подкл.wram)
            changed[0x1880] = 0
            монитор.подкл.wram = bytes(changed)
        монитор.подкл.ошибка = t == 2
        монитор._обновить_карту(монитор.подкл.ram, t)
        монитор._записать_дельту(монитор.подкл.ram, t)
    frames = [json.loads(line) for line in output.getvalue().splitlines()]
    assert frames[0]["wram"]["п"] == "полный"
    assert frames[0]["wram"]["д"]["0x1880"] == 16
    assert frames[1]["wram"] == {"п": "дельта", "д": {"0x1880": 0}}
    assert frames[2]["wram"] is None
    assert frames[3]["wram"]["п"] == "полный"
    restored = bytearray(8192)
    for offset, value in frames[3]["wram"]["д"].items():
        restored[int(offset, 16)] = value
    assert bytes(restored) == монитор.подкл.wram


def test_live_loop_keeps_statistics_when_wram_fails_and_closes_resources(монитор, monkeypatch):
    монитор.подкл.ошибка = True
    def forbidden():
        pytest.fail("--no-netplay не должен запускать опрос")
    monkeypatch.setattr(монитор, "_опрос_нетплей", forbidden)
    report = монитор.запустить()
    assert монитор.подкл.чтений == 3
    assert report["кадров"] > 0
    state = json.loads((монитор.н.export / "positions_state.json").read_text(encoding="utf-8"))
    assert state["доступна"] is False
    assert state["игроки"] == []
    assert монитор._журнал_дельт is None
    assert монитор._стоп.is_set()
    assert not (монитор.н.export / "positions_live.html").exists()


def test_full_monitor_serves_http_and_closes_server(монитор, monkeypatch):
    монитор.н.no_html = False
    монитор.н.no_browser = False
    seen = []
    def open_browser(url):
        with urlopen(url + "positions_state.json", timeout=2) as response:
            seen.append(json.load(response)["доступна"])
        return True
    monkeypatch.setattr(goal4.webbrowser, "open", open_browser)
    report = монитор.запустить()
    assert report["кадров"] > 0
    assert seen == [False]
    assert (монитор.н.export / "positions_live.html").is_file()
    state = json.loads((монитор.н.export / "positions_state.json").read_text(encoding="utf-8"))
    assert state["доступна"] is False
    assert state["ошибка"] == "Слежение остановлено"


def test_map_startup_failure_does_not_stop_statistics(монитор, monkeypatch):
    монитор.н.no_html = False
    монитор.н.no_browser = True
    original = Path.write_text
    def broken(path, *args, **kwargs):
        if path.name == "positions_live.html":
            raise OSError("Карта недоступна для записи")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "write_text", broken)
    report = монитор.запустить()
    assert report["кадров"] > 0
    assert монитор.подкл.чтений == 3
    assert монитор._стоп.is_set()


def test_live_dashboard_embeds_map_without_whole_page_reload():
    page = _Page(goal4.live_html(goal4.СостояниеМатча().сводка(), None, "Первая", "Вторая"))
    frames = [attrs for tag, attrs in page.tags if tag == "iframe"]
    assert len(frames) == 1
    assert frames[0]["src"] == "positions_live.html"
    assert frames[0]["title"]
    assert not any(tag == "meta" and attrs.get("http-equiv") == "refresh"
                   for tag, attrs in page.tags)


def test_map_published_every_polled_frame(монитор, monkeypatch):
    calls = []
    monkeypatch.setattr(монитор, "_сохранить_карту", lambda: calls.append(1))
    монитор.запустить()
    # стартовая публикация + каждый из 3 кадров + финальная при остановке
    assert len(calls) == монитор.подкл.чтений + 2


def test_no_browser_flag():
    assert goal4._разобрать_аргументы(["--no-browser"]).no_browser is True
