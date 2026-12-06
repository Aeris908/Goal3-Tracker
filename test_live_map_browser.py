"""Проверка настоящего HTTP и DOM в отдельном headless Chrome, без живой игры."""

import json
import os
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect

import goal4
import positions
from test_live_map import ПамятьМатча


@pytest.fixture
def browser():
    with playwright.sync_playwright() as engine:
        instance = engine.chromium.launch(channel="chrome", headless=True)
        yield instance
        instance.close()


def test_http_map_updates_recovers_and_keeps_iframe(browser, tmp_path):
    connection = ПамятьМатча()
    options = goal4._разобрать_аргументы([
        "--export", str(tmp_path), "--no-browser", "--no-netplay", "--plain",
        "--team1", "Первая", "--team2", "Вторая",
    ])
    monitor = goal4.ЖивойМонитор(connection, goal4.СостояниеМатча(), options)
    monitor.сост.обработать(connection.ram, 0)
    (tmp_path / "positions_live.html").write_text(positions.точная_карта_html(), encoding="utf-8")
    monitor._обновить_карту(connection.ram, 0)
    monitor._сохранить_карту()
    monitor._отрисовать(monitor.сост.сводка(), False)
    server = goal4.СерверКарты(tmp_path)
    url = server.запустить()
    page = browser.new_page(viewport={"width": 1280, "height": 1100})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        page.goto(url)
        frame = page.frame_locator("#positions-frame")
        expect(frame.locator("#count")).to_have_text("12/12")
        expect(frame.locator("#objects > g")).to_have_count(13)
        expect(frame.locator("#object-0")).to_have_attribute("data-x", "516.0625")
        expect(frame.locator("#object-12")).to_have_attribute("data-y", "193")
        frame.locator("#select-object-0").click()
        expect(frame.locator("#detail-x")).to_have_text("X 516.0625")
        frame.locator("#select-object-1").focus()
        frame.locator("#select-object-1").press("Enter")
        expect(frame.locator("#detail-x")).to_have_text("X 744")
        attack = '<img src=x onerror="window.injected=1">'
        monitor.нетплей = {"серверы": [{"адрес": "127.0.0.1", "порт": 4046, "инстансов": 1,
            "игроки": [{"ник": attack, "роль": "игрок", "маска_hex": "0x1", "контроллеры": [1]}]}]}
        monitor.н.team1 = attack
        page.locator("#positions-frame").evaluate("el => el.contentWindow.testIdentity = 42")
        connection.wram = bytearray(connection.wram)
        connection.wram[0x18A0] = 20
        connection.wram[0x1960 + 12] = 50
        monitor._обновить_карту(connection.ram, 1)
        monitor._сохранить_карту()
        monitor.сост.счёт = (2, 0)
        monitor._отрисовать(monitor.сост.сводка(), False)
        expect(frame.locator("#object-0")).to_have_attribute("data-x", "532.0625")
        expect(frame.locator("#object-12")).to_have_attribute("data-y", "193")
        expect(frame.locator("#object-12")).to_have_attribute("data-z", "50")
        expect(page.locator(".score")).to_have_text("2:0")
        expect(page.locator(".scoreboard .team").first).to_have_text(attack)
        assert page.locator("img").count() == 0
        assert page.evaluate("window.injected") is None
        assert page.locator("#positions-frame").evaluate("el => el.contentWindow.testIdentity") == 42
        expect(frame.locator("#status")).to_contain_text("устарели", timeout=4500)
        expect(frame.locator("#objects")).to_have_attribute("visibility", "hidden")
        monitor._обновить_карту(connection.ram, 4)
        monitor._сохранить_карту()
        expect(frame.locator("#count")).to_have_text("12/12")
        connection.ошибка = True
        monitor._обновить_карту(connection.ram, 5)
        monitor._сохранить_карту()
        expect(frame.locator("#status")).to_have_text("WRAM недоступна")
        expect(frame.locator("#count")).to_have_text("0/12")
        connection.ошибка = False
        monitor._обновить_карту(connection.ram, 6)
        monitor._сохранить_карту()
        expect(frame.locator("#count")).to_have_text("12/12")
        state_file = tmp_path / "positions_state.json"
        state_file.write_text("not json", encoding="utf-8")
        expect(frame.locator("#status")).to_contain_text("Связь потеряна")
        monitor._обновить_карту(connection.ram, 7)
        monitor._сохранить_карту()
        expect(frame.locator("#count")).to_have_text("12/12")
        assert errors == []
    finally:
        page.close()
        server.остановить()


def test_map_polls_faster_than_10hz(browser, tmp_path):
    (tmp_path / "positions_live.html").write_text(positions.точная_карта_html(), encoding="utf-8")
    (tmp_path / "positions_state.json").write_text('{"доступна": false}', encoding="utf-8")
    server = goal4.СерверКарты(tmp_path)
    url = server.запустить()
    page = browser.new_page()
    requests = []
    page.on("request", lambda r: requests.append(1) if "positions_state.json" in r.url else None)
    try:
        page.goto(url + "positions_live.html")
        page.wait_for_timeout(700)
        assert len(requests) >= 12, f"только {len(requests)} запросов за 0.7 с"
    finally:
        page.close()
        server.остановить()


def test_map_keeps_fresh_positions_through_one_failed_request(browser,tmp_path):
    import time
    connection = ПамятьМатча()
    frame = positions.точные_позиции(connection.wram,connection.ram)
    (tmp_path/'positions_live.html').write_text(positions.точная_карта_html(),encoding='utf-8')
    server = goal4.СерверКарты(tmp_path)
    url = server.запустить()
    page = browser.new_page()
    fault = {'next':False,'seen':False}
    def respond(route):
        if fault['next']:
            fault.update(next=False,seen=True)
            route.fulfill(status=503,body='temporary failure')
        else:
            route.fulfill(json={**frame,'обновлено':time.time()})
    page.route('**/positions_state.json',respond)
    try:
        page.goto(url+'positions_live.html')
        expect(page.locator('#count')).to_have_text('12/12')
        page.evaluate("window.hiddenUpdates=0; new MutationObserver(()=>{if(document.querySelector('#objects').getAttribute('visibility')==='hidden') window.hiddenUpdates++}).observe(document.querySelector('#objects'),{attributes:true,attributeFilter:['visibility']})")
        fault['next'] = True
        page.wait_for_timeout(200)
        assert fault['seen']
        expect(page.locator('#objects')).to_have_attribute('visibility','visible')
        assert page.evaluate('window.hiddenUpdates') == 0
    finally:
        page.close()
        server.остановить()


def test_map_mobile_names_and_coordinates_are_safe(browser, tmp_path):
    connection = ПамятьМатча()
    root = Path(__file__).resolve().parent
    connection.wram = (root / "Mednafen 0.9.48.C0_doom/sav/Goal 3 NST [T358].a37a0ab0ed1702f5f1ee9cc8ac22da5a.sav").read_bytes()
    state = positions.точные_позиции(connection.wram, connection.ram)
    import time
    state.update({"обновлено": time.time(), "т": 12, "команды": ["Первая", "Вторая"]})
    for p in state["игроки"]:
        p["пад"] = p["объект"] + 1
        # Explicit UI fixture: the decoder does not infer a bot from an
        # unconfirmed/reset controller table (see the WRAM pad-map audit).
        p["контроллер"] = "бот"
    state["игроки"][0]["контроллер"] = "человек"
    state["игроки"][2]["контроллер"] = "неизвестно"
    state["игроки"][0]["ник"] = '<img src=x onerror="window.injected=1">'
    (tmp_path / "positions_live.html").write_text(positions.точная_карта_html(), encoding="utf-8")
    (tmp_path / "positions_state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    server = goal4.СерверКарты(tmp_path)
    url = server.запустить()
    page = browser.new_page(viewport={"width": 375, "height": 900})
    try:
        page.goto(url + "positions_live.html")
        expect(page.locator("#count")).to_have_text("12/12")
        attack = '<img src=x onerror="window.injected=1">'
        expect(page.locator("#object-0 .object-label")).to_have_text(attack)
        expect(page.locator("#select-object-0 span")).to_have_text(attack)
        expect(page.locator("#object-1 .object-label")).to_have_text("бот")
        expect(page.locator("#select-object-1 span")).to_have_text("бот")
        expect(page.locator("#object-2 .object-label")).to_have_text("управление неизвестно")
        expect(page.locator("#object-12 .object-label")).to_have_text("мяч")
        page.locator("#select-object-0").click()
        expect(page.locator("#detail-name")).to_have_text(attack)
        expect(page.locator("#detail-extra")).to_contain_text("PAD 1")
        assert page.locator("img").count() == 0
        assert page.evaluate("window.injected") is None
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("#select-object-11").click()
        expect(page.locator("#detail-x")).to_have_text(f"X {state['игроки'][11]['x']:.15g}")
        artifacts = Path(os.environ.get("MAP_TEST_ARTIFACTS", str(tmp_path)))
        page.screenshot(path=str(artifacts / "map_mobile.png"), full_page=True)
        page.set_viewport_size({"width": 1100, "height": 1100})
        page.screenshot(path=str(artifacts / "map_desktop.png"), full_page=True)
    finally:
        page.close()
        server.остановить()
