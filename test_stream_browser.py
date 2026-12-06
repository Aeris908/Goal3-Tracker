"""Broadcast layout and connection transitions over the real local server."""
import time
from pathlib import Path

from playwright.sync_api import expect
from test_live_map_browser import browser
from test_tracker_web import web
from test_minibattle import report


def test_stream_layout_hide_reconnect_and_obs(browser, web):
    page = browser.new_page(viewport={'width': 390, 'height': 720})
    map_requests = []
    page.on('request',lambda request:map_requests.append(request.url) if 'positions_' in request.url else None)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    address = f'http://127.0.0.1:{web.server.server_port}/?view=stream&dock=test-stream'
    page.goto(address)
    expect(page.locator('#live-score')).to_have_text('— : —')
    expect(page).to_have_title('Минибатл — Goal 4 [test-stream]')
    page.locator('#scene-fullscreen').click()
    page.wait_for_function('document.fullscreenElement !== null')
    page.evaluate('document.exitFullscreen()')
    page.wait_for_function('document.fullscreenElement === null')
    live = {'кадров': 50, 'команды': {'имена': ['Япония', 'Германия']},
            'счёт': {'команда_1': 2, 'команда_2': 1}, 'фаза': {'имя': 'Игра идёт'},
            'тайм': 1, 'табло': '1:32', 'т_матча': 88, 'матч_номер': 1,
            'карта': {'игроки': [{'команда':1,'пад':1,'ник':'Aeros','контроллер':'человек'},
                               {'команда':2,'пад':2,'ник':'Rival','контроллер':'человек'}]}}
    web.connection(True, 'Mednafen подключён')
    live['карта']['игроки'].extend({'команда':side,'пад':2*slot+side,'ник':f'Игрок {slot+1}','контроллер':'человек'} for side in (1,2) for slot in range(1,6))
    web.publish(report(), live)
    expect(page.locator('#arena-score')).to_have_text('2 : 1')
    expect(page.locator('#arena-time, #arena-phase')).to_have_count(0)
    expect(page.locator('#arena-team-one')).to_have_text('Япония')
    expect(page.locator('#arena-roster-one')).to_contain_text('Aeros')
    expect(page.locator('#arena-roster-two')).to_contain_text('Rival')
    expect(page.locator('iframe')).to_have_count(0)
    for width, height in [(390, 720), (320, 560), (768, 360), (1280, 900)]:
        page.set_viewport_size({'width': width, 'height': height})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        expect(page.locator('#arena-score')).to_be_visible()
    for width,height in [(1920,1080),(1280,720),(2560,1440)]:
        page.set_viewport_size({'width':width,'height':height})
        page.wait_for_function("Math.abs(parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--scene-scale'))-Math.min(innerWidth/1920,innerHeight/1080)) < 0.00001")
        for selector in ['.arena-game','.arena-chat']:
            box = page.locator(selector).bounding_box()
            assert box['x'] >= 0 and box['y'] >= 0 and box['x']+box['width'] <= width+.1 and box['y']+box['height'] <= height+.1
        assert page.evaluate('document.documentElement.scrollHeight <= innerHeight')
    page.set_viewport_size({'width': 1920, 'height': 1080})
    page.wait_for_function("parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--scene-scale')) === 1")
    for selector in ['.arena-game','.arena-rail','.arena-chat','.chat-slot','#arena-roster-two li:last-child']:
        box = page.locator(selector).bounding_box()
        assert box and 0 <= box['x'] and 0 <= box['y'] and box['x']+box['width'] <= 1920.1 and box['y']+box['height'] <= 1080.1
    assert page.evaluate('document.documentElement.scrollHeight <= innerHeight')
    expect(page.locator('#live-meta')).not_to_contain_text('наблюдения')
    folder = Path('output/stream-review')
    folder.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(folder / 'stream.png'), full_page=True)
    game = page.locator('.arena-game').bounding_box()
    rail = page.locator('.arena-rail').bounding_box()
    assert rail['x'] >= game['x'] + game['width']
    assert game['width'] == 1024 and game['height'] == 896
    assert game['x'] == 48 and game['y'] == 148
    page.locator('.arena-series').hover()
    expect(page.locator('#arena-break-main')).to_be_visible()
    assert page.locator('#arena-break-main').evaluate('el=>getComputedStyle(el).opacity') == '1'
    page.locator('.arena-series').hover()
    page.locator('#arena-break-main').click()
    expect(page.locator('.arena-recap')).to_be_visible()
    expect(page.locator('.arena-live')).to_be_hidden()
    expect(page.locator('.recap-chart')).to_have_count(6)
    assert page.evaluate('document.documentElement.scrollHeight <= innerHeight')
    expect(page.locator('.facts-section')).to_be_hidden()
    overview = page.locator('.recap-recent').bounding_box()
    assert overview['y'] + overview['height'] <= 1080
    expect(page.locator('.participants-panel')).to_be_hidden()
    page.screenshot(path=str(folder / 'break.png'), full_page=True)
    page.locator('[data-recap="players"]').click()
    expect(page.locator('.participants-panel')).to_be_visible()
    page.locator('[data-recap="comparison"]').click()
    expect(page.locator('.series-board')).to_be_visible()
    page.locator('[data-recap="matches"]').click()
    expect(page.locator('.history-panel')).to_be_visible()
    expect(page.locator('.environment-panel')).to_be_visible()
    page.locator('#arena-resume').click()
    expect(page.locator('.arena-live')).to_be_visible()
    expect(page.locator('.arena-recap')).to_be_hidden()
    page.keyboard.press('h')
    expect(page.locator('main')).to_be_hidden()
    page.wait_for_timeout(1400)
    page.keyboard.press('h')
    expect(page.locator('#live-score')).to_have_text('2 : 1')
    page.locator('#stream-options').click()
    page.locator('#overlay-toggle').click()
    assert 'obs=1' in page.url
    assert page.evaluate('getComputedStyle(document.body).backgroundColor') == 'rgba(0, 0, 0, 0)'
    page.reload()
    expect(page.locator('body')).to_have_class(__import__('re').compile('obs-mode'))
    web.updated_at = time.time() - 20
    expect(page.locator('#connection')).to_contain_text('Данные задерживаются')
    expect(page.locator('#stream-connection')).to_be_visible()
    expect(page.locator('#stream-connection')).to_contain_text('Данные задерживаются')
    web.connection(False, 'Нет Mednafen')
    expect(page.locator('#connection')).to_have_text('Нет Mednafen')
    expect(page.locator('#stream-connection')).to_have_text('Нет Mednafen')
    expect(page.locator('#live-score')).to_have_text('2 : 1')
    web.connection(True, 'Mednafen подключён')
    web.publish(report(), live)
    expect(page.locator('#connection')).to_have_text('Mednafen подключён')
    page.locator('#stream-options').click()
    page.locator('#view-toggle').click()
    expect(page.locator('.participants-panel')).to_be_visible()
    page.screenshot(path=str(folder / 'full.png'), full_page=True)
    assert not errors
    assert not map_requests
    page.close()


def test_obs_source_has_no_controls_and_follows_break_state(browser, web):
    preview = browser.new_page(viewport={'width': 390, 'height': 720})
    preview.goto(f'http://127.0.0.1:{web.server.server_port}/?view=stream&dock=preview')
    expect(preview.locator('#arena-break')).to_be_visible()
    expect(preview.locator('#stream-tools')).to_be_hidden()
    preview.locator('#obs-link').click()
    expect(preview.locator('#obs-dialog')).to_be_visible()
    preview.locator('#obs-layout').select_option('frame')
    expect(preview.locator('#obs-layout')).to_have_value('frame')
    expect(preview.locator('#obs-game-placement')).to_contain_text('1195 × 1080')
    address = preview.locator('#obs-url').input_value()
    assert address.endswith('/obs?layout=frame')
    preview.keyboard.press('Escape')
    expect(preview.locator('#obs-dialog')).to_be_hidden()

    output = browser.new_page(viewport={'width': 1920, 'height': 1080})
    output.goto(address)
    expect(output.locator('.arena-live')).to_be_visible()
    for selector in ('.broadcast-toolbar', '#obs-setup', '#scene-fullscreen', '#stream-connection', '#stream-preflight',
                     '#arena-break-main', '#arena-edit-participants', '#recovery-note'):
        expect(output.locator(selector)).to_be_hidden()
    assert output.locator('.arena-game').bounding_box() == {'x': 0, 'y': 0, 'width': 1195, 'height': 1080}
    assert output.locator('.arena-game').evaluate('el => getComputedStyle(el).backgroundColor') == 'rgba(0, 0, 0, 0)'
    assert output.locator('.arena-game').evaluate('el => getComputedStyle(el, "::before").content') == 'none'
    for selector in ('.arena-series', '.arena-rail', '.arena-match', '.arena-team.home', '.arena-team.away', '.arena-chat'):
        box = output.locator(selector).bounding_box()
        assert box and box['x'] >= 1195 and box['x'] + box['width'] <= 1920
        assert box['y'] >= 0 and box['y'] + box['height'] <= 1080
    expect(output.locator('.chat-guide')).to_be_hidden()
    players = [{'команда': side, 'пад': pad, 'ник': f'Игрок {pad}', 'контроллер': 'человек'}
               for side in (1, 2) for pad in range(side, 13, 2)]
    web.publish(report(), {'кадров': 50, 'команды': {'имена': ['Япония 1', 'Италия']},
                           'счёт': {'команда_1': 1, 'команда_2': 0}, 'табло': '1:06',
                           'карта': {'игроки': players},
                           'голы': [{'команда': 1, 'пад_автора': 1, 'счёт_после': [1, 0]}]})
    expect(output.locator('#arena-score')).to_have_text('1 : 0')
    expect(output.locator('#arena-score-home')).to_have_css('color', 'rgb(118, 172, 255)')
    expect(output.locator('#arena-score-away')).to_have_css('color', 'rgb(255, 121, 133)')
    expect(output.locator('#arena-time, #arena-phase')).to_have_count(0)
    expect(output.locator('#arena-roster-one li')).to_have_count(6)
    expect(output.locator('#arena-roster-two li')).to_have_count(6)
    expect(output.locator('#arena-roster-two .roster-pad').last).to_have_text('12')
    expect(output.locator('#arena-roster-two .roster-pad').last).to_be_visible()
    web.command('side_names', {'names': ['Север', 'Юг']})
    expect(output.locator('#air-name-one')).to_have_text('Север')
    expect(output.locator('#air-name-two')).to_have_text('Юг')
    expect(output.locator('#arena-team-one')).to_have_text('Япония 1')
    expect(output.locator('#arena-team-two')).to_have_text('Италия')
    expect(output.locator('#last-goal-label')).to_contain_text('Япония 1')
    for selector in ('.arena-series-score', '#arena-score', '#last-goal-score'):
        score = output.locator(selector)
        box = score.bounding_box()
        separator = score.locator('.score-separator').bounding_box()
        assert abs((box['x'] + box['width'] / 2) - (separator['x'] + separator['width'] / 2)) < 1
        assert abs((box['y'] + box['height'] / 2) - (separator['y'] + separator['height'] / 2)) < 1
    caption = output.locator('#arena-match-label').bounding_box()
    wins = output.locator('.arena-wins > span').bounding_box()
    assert caption['y'] == wins['y'] and caption['height'] == wins['height']
    chat_output = browser.new_page(viewport={'width': 1920, 'height': 1080})
    chat_output.goto(address + '&chat=1')
    assert chat_output.locator('.arena-chat').bounding_box() == {'x': 1215, 'y': 780, 'width': 685, 'height': 280}
    expect(chat_output.locator('.arena-chat')).to_have_css('background-color', 'rgba(0, 0, 0, 0)')
    expect(output.locator('#last-goal-author')).to_have_text('Игрок 1')
    for width, height in ((1920, 1080), (1280, 720)):
        output.set_viewport_size({'width': width, 'height': height})
        scale = width / 1920
        output.wait_for_function(
            'scale => Math.abs(parseFloat(document.documentElement.style.getPropertyValue("--scene-scale")) - scale) < .00001',
            arg=scale)
        game = output.locator('.arena-game').bounding_box()
        rail = output.locator('.arena-rail').bounding_box()
        chat = output.locator('.arena-chat').bounding_box()
        assert abs(game['height'] - height) < 0.1
        assert rail['x'] >= game['x'] + game['width']
        assert rail['y'] + rail['height'] <= chat['y']
        assert chat['y'] + chat['height'] <= height + 0.1

    preview.locator('#arena-break').click()
    expect(output.locator('.arena-recap')).to_be_visible()
    expect(chat_output.locator('.arena-recap')).to_be_visible()
    expect(chat_output.locator('.arena-chat')).to_be_hidden()
    chat_output.close()
    expect(output.locator('.recap-tabs')).to_be_hidden()
    expect(preview.locator('#arena-break')).to_have_text('Продолжить')
    for tab, panel in (('comparison', '.series-board'), ('players', '.participants-panel'),
                       ('matches', '.history-panel'), ('overview', '.recap-overview')):
        preview.locator(f'.recap-tabs [data-recap="{tab}"]').click()
        expect(output.locator('body')).to_have_attribute('data-recap', tab)
        expect(output.locator(panel)).to_be_visible()
    preview.locator('.recap-tabs [data-recap="players"]').click()
    expect(output.locator('body')).to_have_attribute('data-recap', 'players')
    output.reload()
    expect(output.locator('.participants-panel')).to_be_visible()
    preview.keyboard.press('Control+Shift+F9')
    expect(output.locator('.arena-live')).to_be_visible()
    web.toggle_break()
    expect(output.locator('.recap-overview')).to_be_visible()
    web.toggle_break()
    expect(output.locator('.arena-live')).to_be_visible()
    preview.close()
    output.close()


def test_full_game_obs_output_leaves_game_visible(browser, web):
    origin = f'http://127.0.0.1:{web.server.server_port}'
    preview = browser.new_page()
    preview.goto(f'{origin}/?view=stream')
    preview.locator('#obs-link').click()
    expect(preview.locator('#obs-layout')).to_have_value('full-game')
    address = preview.locator('#obs-url').input_value()
    assert address == f'{origin}/obs'

    output = browser.new_page(viewport={'width': 1920, 'height': 1080})
    output.add_init_script('delete AbortSignal.timeout; delete Array.prototype.at;')
    output.goto(address)
    hud = output.locator('.game-hud')
    expect(hud).to_be_hidden()
    live = {'кадров': 50, 'команды': {'имена': ['Япония', 'Бразилия']},
            'счёт': {'команда_1': 2, 'команда_2': 1}, 'матч_номер': 3, 'табло': '1:32'}
    web.publish(report(), live)
    expect(output.locator('#game-hud-home')).to_have_text('Япония')
    expect(output.locator('#game-hud-away')).to_have_text('Бразилия')
    expect(output.locator('#game-hud-score')).to_have_text('2 : 1')
    expect(output.locator('#game-hud-clock')).to_have_count(0)
    expect(output.locator('#game-hud-match')).to_have_text('Матч 3')
    for selector in ('.arena-live', '.arena-chat', '#stream-preflight', '.broadcast-toolbar'):
        expect(output.locator(selector)).to_be_hidden()
    for width, height in ((1920, 1080), (1280, 720)):
        output.set_viewport_size({'width': width, 'height': height})
        scale = width / 1920
        output.wait_for_function(
            'scale => Math.abs(parseFloat(document.documentElement.style.getPropertyValue("--scene-scale")) - scale) < .00001',
            arg=scale)
        box = hud.bounding_box()
        assert box['x'] >= 0 and box['x'] + box['width'] <= (width - height * 8 / 7) / 2
        assert output.evaluate(
            "[document.documentElement, document.body, document.querySelector('main')].every("
            "element => getComputedStyle(element).backgroundColor === 'rgba(0, 0, 0, 0)')")

    web.toggle_break()
    expect(hud).to_be_hidden()
    expect(output.locator('.arena-recap')).to_be_visible()
    assert output.locator('main').evaluate("element => getComputedStyle(element).backgroundColor") == 'rgb(23, 24, 28)'
    web.toggle_break()
    expect(output.locator('.arena-recap')).to_be_hidden()
    expect(hud).to_be_visible()
    preview.close()
    output.close()

    offline = browser.new_page(java_script_enabled=False)
    for url in (address, f'{origin}/?view=stream&output=1'):
        offline.goto(url)
        expect(offline.locator('.app-bar')).to_be_hidden()
        expect(offline.locator('main')).to_be_hidden()
        expect(offline.locator('html')).to_have_css('background-color', 'rgba(0, 0, 0, 0)')
    offline.close()


def test_showcase_works_without_mednafen_or_match_api(browser, web):
    page = browser.new_page(viewport={'width': 1920, 'height': 1080})
    api_calls = []
    errors = []
    page.on('request', lambda request: api_calls.append(request.url) if '/api/' in request.url else None)
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(f'http://127.0.0.1:{web.server.server_port}/?showcase=1')
    expect(page.locator('#showcase-caption')).to_contain_text('демонстрационные данные')
    expect(page.locator('#game-hud-score')).to_have_text('1 : 1')
    page.locator('#showcase-goal').click()
    expect(page.locator('#game-hud-score')).to_have_text('2 : 1')
    page.locator('#showcase-break').click()
    expect(page.locator('.arena-recap')).to_be_visible()
    expect(page.locator('#recap-wins-one')).to_have_text('2')
    expect(page.locator('#recap-recent-matches li').first).to_contain_text('2 : 1')
    expect(page.locator('#showcase-pitch')).to_be_hidden()
    for width, height in ((1920, 1080), (1280, 720), (390, 720)):
        page.set_viewport_size({'width': width, 'height': height})
        expect(page.locator('#showcase-controls')).to_be_in_viewport()
        expect(page.locator('#recap-recent-matches')).to_be_in_viewport(ratio=1)
    page.locator('#showcase-match').click()
    expect(page.locator('#game-hud-score')).to_have_text('2 : 1')
    page.locator('#showcase-goal').click()
    expect(page.locator('#game-hud-score')).to_have_text('1 : 1')
    page.locator('#showcase-fullscreen').click()
    page.wait_for_function('document.fullscreenElement !== null')
    assert not api_calls
    assert not errors
    page.close()


def test_stream_preflight_shows_frames_and_only_saved_final_scores(browser, web):
    page = browser.new_page(viewport={'width': 390, 'height': 720})
    page.goto(f'http://127.0.0.1:{web.server.server_port}/?view=stream')
    expect(page.locator('#preflight-connection')).to_have_text('Нет подключения')
    expect(page.locator('#preflight-frame')).to_have_text('Кадров пока нет')
    web.command('new', {'title': 'Проверочная серия'})
    web.connection(True, pid=123)
    web.observe_match('first', 'idle')
    expect(page.locator('#preflight-connection')).to_have_text('Подключён · ждём кадры')
    web.publish_positions({'обновлено': time.time()})
    expect(page.locator('#preflight-connection')).to_have_text('Подключён')
    expect(page.locator('#preflight-series')).to_have_text('Проверочная серия')
    expect(page.locator('#stream-recording')).to_have_text('Готово к записи · можно начинать матч')
    web.observe_match('first', 'playing')
    web.publish(report('first', goals=(1, 0)))
    expect(page.locator('#preflight-saved')).to_have_text('В этой серии завершённых матчей пока нет')
    web.publish(report('first', goals=(2, 1)), final=True)
    expect(page.locator('#preflight-saved a')).to_have_text('Матч 1 · 2 : 1')
    web.publish_positions({'обновлено': time.time() - 20})
    expect(page.locator('#preflight-connection')).to_have_text('Кадры задерживаются')
    page.locator('#stream-preflight summary').click()
    expect(page.locator('#preflight-frame')).to_be_hidden()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.close()


def test_edit_team_names_and_protect_manual_nick_from_late_auto(browser, web):
    live = {'кадров':100,'команды':{'имена':['Япония','Италия']},
            'счёт':{'команда_1':0,'команда_2':0},
            'карта':{'игроки':[{'команда':1,'пад':1,'ник':'Из игры','контроллер':'человек'},
                              {'команда':2,'пад':2,'ник':'','контроллер':'человек'}]}}
    web.publish(report(), live)
    page = browser.new_page(viewport={'width':1120,'height':1080})
    page.goto(f'http://127.0.0.1:{web.server.server_port}/?view=stream')
    expect(page.locator('#arena-roster-one')).to_contain_text('Из игры')
    expect(page.locator('#arena-roster-two')).to_contain_text('Игрок 2')
    expect(page.locator('#arena-roster-two .roster-pad')).to_be_visible()
    expect(page.locator('#arena-roster-two .roster-pad')).to_have_text('2')
    page.locator('#side-name-one').fill('Команда А')
    page.wait_for_timeout(1500)
    expect(page.locator('#side-name-one')).to_have_value('Команда А')
    page.locator('#side-name-two').fill('Команда Б')
    page.locator('#save-side-names').click()
    expect(page.locator('#side-names-status')).to_have_text('Сохранено')
    page.reload()
    expect(page.locator('#side-name-one')).to_have_value('Команда А')
    expect(page.locator('#side-name-two')).to_have_value('Команда Б')
    page.locator('.arena-rail').hover()
    page.locator('#arena-edit-participants').click()
    automatic = page.locator('#participants-form input[name="1"]')
    manual = page.locator('#participants-form input[name="2"]')
    expect(automatic).to_have_value('Из игры')
    assert automatic.get_attribute('readonly') is not None
    expect(manual).to_be_editable()
    manual.fill('Мой постоянный ник')
    page.locator('#participants-form button[type="submit"]').click()
    expect(page.locator('#participants-dialog')).not_to_be_visible()
    expect(page.locator('#arena-roster-two')).to_contain_text('Мой постоянный ник')
    live['карта']['игроки'][1]['ник'] = 'Поздно подтянутый ник'
    web.publish(report(), live)
    page.wait_for_timeout(1500)
    expect(page.locator('#arena-roster-two')).to_contain_text('Мой постоянный ник')
    page.reload()
    expect(page.locator('#arena-roster-two')).to_contain_text('Мой постоянный ник')
    page.locator('.arena-rail').hover()
    page.locator('#arena-edit-participants').click()
    expect(page.locator('#participants-form input[name="2"]')).to_have_value('Мой постоянный ник')
    assert page.locator('#participants-form input[name="2"]').get_attribute('readonly') is None
    assert web.snapshot()['minibattle']['participants']['1']['name_source'] == 'auto'
    assert web.snapshot()['minibattle']['participants']['2']['name_source'] == 'manual'
    page.close()

def test_stream_sorts_pads_and_shows_goal_author(browser, web):
    page = browser.new_page(viewport={'width': 1920, 'height': 1080})
    live = {'кадров': 50, 'карта': {'игроки': [
        {'команда': 1, 'пад': pad, 'ник': f'Name{pad}', 'контроллер': 'человек'}
        for pad in [11, 3, 1, 9, 5, 7]]}, 'голы': []}
    web.publish(report(), live)
    page.goto(f'http://127.0.0.1:{web.server.server_port}/?view=stream')
    expect(page.locator('#arena-roster-one small')).to_have_text(['1', '3', '5', '7', '9', '11'])
    expect(page.locator('#arena-roster-one .roster-goals')).to_have_count(0)
    live['голы'] = [{'пад_автора': 3}]
    web.publish(report(), live)
    expect(page.locator('#arena-roster-one .roster-goals')).to_have_text('1')
    expect(page.locator('#arena-roster-one .roster-goals').get_by_role('img', name='Голы')).to_be_visible()
    live['голы'].append({'пад_автора': None})
    web.publish(report(), live)
    expect(page.locator('#arena-roster-one .roster-goals')).to_have_count(1)
    live['голы'] = []
    live['голы_по_падам'] = {'3': 0}
    live['автоголы_по_падам'] = {'3': 1}
    web.publish(report(), live)
    expect(page.locator('#arena-roster-one .roster-goals')).to_have_count(0)
    expect(page.locator('#arena-roster-one .roster-own-goals')).to_have_text('1')
    expect(page.locator('#arena-roster-one .roster-own-goals').get_by_role('img', name='Автоголы')).to_be_visible()
    page.close()


def test_break_series_overview_updates_without_counting_live_win(browser, web):
    page = browser.new_page(viewport={'width': 1920, 'height': 1080})
    page.goto(f'http://127.0.0.1:{web.server.server_port}/?view=stream')
    page.locator('.arena-series').hover()
    page.locator('#arena-break-main').click()
    expect(page.locator('#recap-series-note')).to_have_text('Завершённых матчей пока нет')
    expect(page.locator('#recap-recent-matches')).to_contain_text('Результаты появятся')
    attack = '<img src=x onerror="window.injected=1">'
    web.store.command('side_names', {'names': [attack, 'Команда с длинным названием ' * 2]})
    for i in range(5):
        goals = (1, 2) if i in (2, 3) else (2, 1)
        web.publish(report(uid=f'overview-{i}', goals=goals), final=True)
    web.publish(report(uid='overview-live', goals=(0, 4)))
    expect(page.locator('#recap-wins-one')).to_have_text('5')
    expect(page.locator('#recap-wins-two')).to_have_text('0')
    expect(page.locator('#recap-side-one')).to_have_text(attack)
    expect(page.locator('#recap-side-one img')).to_have_count(0)
    assert page.evaluate('window.injected') is None
    expect(page.locator('#recap-coverage')).to_contain_text('текущий матч включён')
    expect(page.locator('#recap-recent-matches li')).to_have_count(4)
    expect(page.locator('#recap-recent-matches li').first).to_contain_text('В игре')
    expect(page.locator('#recap-recent-matches li').first).to_contain_text('0 : 4')
    for width, height in [(1920, 1080), (1280, 720), (390, 720)]:
        page.set_viewport_size({'width': width, 'height': height})
        page.wait_for_function("Math.abs(parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--scene-scale'))-Math.min(innerWidth/1920,innerHeight/1080)) < 0.00001")
        box = page.locator('.recap-recent').bounding_box()
        assert box and box['y'] + box['height'] <= height + .1
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.close()


def test_last_goal_uses_live_identity_and_resets_with_next_match(browser, web):
    page = browser.new_page(viewport={'width': 1920, 'height': 1080})
    live = {'кадров': 50, 'команды': {'имена': ['Япония', 'Германия']},
            'счёт': {'команда_1': 2, 'команда_2': 1},
            'игроки': [{'пад': 1, 'команда': 1, 'ник': 'Aeros'},
                      {'пад': 3, 'команда': 1, 'ник': 'Kuro'}],
            'голы': [{'команда': 1, 'пад_автора': 1, 'ассистент': 3, 'счёт_после': [2, 1]}]}
    web.publish(report(), live)
    page.goto(f'http://127.0.0.1:{web.server.server_port}/?view=stream')
    expect(page.locator('#last-goal-author')).to_have_text('Aeros')
    expect(page.locator('#last-goal-assist')).to_have_text('Передача: Kuro')
    expect(page.locator('#last-goal-label')).to_have_text('Последний гол · Япония')
    expect(page.locator('#last-goal-score')).to_have_text('2 : 1')
    live['голы'] = [{'команда': 2, 'пад_автора': 1, 'автогол': True, 'счёт_после': [2, 2]}]
    web.publish(report(), live)
    expect(page.locator('#last-goal-label')).to_have_text('Автогол · Германия')
    expect(page.locator('#last-goal-assist')).to_have_text('Мяч в свои ворота')
    live['голы'] = [{'команда': 1, 'пад_автора': None}]
    web.publish(report(), live)
    expect(page.locator('#last-goal-author')).to_have_text('Автор не определён')
    expect(page.locator('#last-goal-score')).to_have_text('— : —')
    live['голы'] = []
    web.publish(report(uid='next-match'), live)
    expect(page.locator('#last-goal-author')).to_have_text('Голов пока нет')
    page.close()
