"""Local dashboard API boundaries and persisted report publication."""
from http.client import HTTPConnection
import json

import pytest

from tracker_web import TrackerWeb
from test_minibattle import report


@pytest.fixture
def web(tmp_path):
    app = TrackerWeb(tmp_path)
    app.start()
    yield app
    app.close()


def request(app, path='/api/state', method='GET', payload=None, headers=None):
    port = app.server.server_port
    connection = HTTPConnection('127.0.0.1', port, timeout=3)
    body = json.dumps(payload).encode() if payload is not None else None
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def post(app, payload, **extra):
    headers = {'X-Tracker-Token': app.token,
               'Origin': f'http://127.0.0.1:{app.server.server_port}',
               'Content-Type': 'application/json'}
    headers.update(extra)
    return request(app, '/api/command', 'POST', payload, headers)


def test_preflight_retains_last_durable_score_on_write_error(web, monkeypatch):
    import minibattle

    web.publish(report('first', goals=(2, 1)), final=True)
    original = minibattle._write
    def fail_series_write(path, data):
        if path.name == 'minibattle.json':
            raise OSError('write failed')
        original(path, data)
    with monkeypatch.context() as patch:
        patch.setattr(minibattle, '_write', fail_series_write)
        with pytest.raises(OSError, match='write failed'):
            web.publish(report('first', goals=(3, 1)), final=True)
    assert web.snapshot()['last_saved_match']['score'] == [2, 1]


def test_occupied_obs_port_is_not_shared(web, tmp_path):
    other = TrackerWeb(tmp_path / 'second')
    try:
        other.start(port=web.server.server_port)
        assert other.server.server_port != web.server.server_port
    finally:
        other.close()


def test_recap_tab_is_shared_and_resets_each_break(web):
    def state():
        return json.loads(request(web)[2])

    assert state()['recap_tab'] == 'overview'
    assert post(web, {'action': 'recap_tab', 'tab': 'players'})[0] == 400
    web.toggle_break()
    series_id = state()['minibattle']['id']
    for tab in ('comparison', 'players', 'matches', 'overview'):
        status, _, body = post(web, {'action': 'recap_tab', 'tab': tab, 'series_id': series_id})
        assert status == 200
        assert json.loads(body)['recap_tab'] == state()['recap_tab'] == tab
    assert post(web, {'action': 'recap_tab', 'tab': 'other'})[0] == 400
    assert post(web, {'action': 'recap_tab', 'tab': 'players', 'series_id': 'old'})[0] == 400
    assert post(web, {'action': 'recap_tab', 'tab': 'matches'})[0] == 200
    assert post(web, {'action': 'resume'})[0] == 200
    web.toggle_break()
    assert state()['recap_tab'] == 'overview'


def test_new_series_before_kickoff_records_first_match_even_with_same_uid(web):
    web.connection(True, pid=123)
    web.observe_match('first', 'idle')
    web.command('new', {'title': 'На стриме'})
    assert web.snapshot()['recording'] == 'ready'
    web.observe_match('first', 'playing')
    web.publish(report('first'), final=True)
    web.observe_match('first', 'ended')
    assert web.snapshot()['minibattle']['totals']['completed'] == 1
    assert web.snapshot()['recording'] == 'ready'


def test_new_series_during_demo_does_not_inherit_the_previous_match(web):
    web.connection(True, pid=123)
    web.observe_match('old', 'playing')
    web.publish(report('old'))
    web.observe_match('old', 'demo')
    assert web.snapshot()['recording'] == 'demo'
    web.command('new', {'title': 'После демо'})
    web.publish(report('old', goals=(4, 1)), final=True)
    web.observe_match('first', 'playing')
    web.publish(report('first'))
    assert [m['uid'] for m in web.snapshot()['minibattle']['matches']] == ['first']


def test_new_series_midgame_writes_old_final_to_previous_archive(web):
    web.connection(True, pid=123)
    web.observe_match('first', 'playing')
    web.publish(report('first'))
    previous_id = web.store.data['id']
    web.command('new', {'title': 'Со следующего матча'})
    assert web.snapshot()['recording'] == 'next'
    web.publish(report('first', goals=(4, 1)), final=True)
    web.observe_match('first', 'ended')
    assert web.snapshot()['recording'] == 'ready'
    web.observe_match('second', 'playing')
    web.publish(report('first'), {'счёт': {'команда_1': 8}})
    web.publish(report('second', goals=(1, 0)))
    assert [m['uid'] for m in web.snapshot()['minibattle']['matches']] == ['second']
    old = json.loads((web.store.root / previous_id / 'minibattle.json').read_text(encoding='utf-8'))
    assert old['status'] == 'finished' and old['matches']['first']['final']
    assert old['matches']['first']['report']['счёт']['команда_1'] == 4


def test_new_series_clears_names_score_and_map_and_rejects_old_edits(web):
    web.observe_match('old', 'playing')
    web.command('participants', {'participants': {'1': 'Ручной'}})
    web.command('side_names', {'names': ['А', 'Б']})
    old = web.snapshot()['minibattle']['id']
    live = {'кадров': 100, 'карта': {'игроки': [
        {'пад': 2, 'команда': 2, 'ник': 'Старый ник', 'контроллер': 'человек'}]}}
    web.publish(report('old'), live)
    web.publish_positions({'доступна': True, 'мяч': {'x': 300}})
    with web._lock:
        web.publish_live(report('old'), live)
        web.command('new', {})
    web.publish(report('old'), live, final=True)
    snap = web.snapshot()
    assert snap['minibattle']['participants'] == {}
    assert snap['minibattle']['matches'] == []
    assert snap['minibattle']['side_names'] == ['', '']
    assert snap['live'] is None
    assert not web.positions_snapshot()['доступна']
    assert post(web, {'action': 'side_names', 'names': ['А', 'Б'], 'series_id': old})[0] == 400
    archive = json.loads((web.store.root / old / 'minibattle.json').read_text(encoding='utf-8'))
    assert set(archive['participants']) == {'1', '2'}
    web.observe_match('next', 'playing')
    live['карта']['игроки'][0]['ник'] = 'Новый ник'
    web.publish(report('next'), live)
    assert web.positions_snapshot()['доступна']
    assert web.snapshot()['minibattle']['participants']['2']['name'] == 'Новый ник'


def test_finish_waits_for_the_actual_final_score(web):
    web.connection(True)
    web.observe_match('current', 'playing')
    web.publish(report('current', goals=(1, 0)))
    web.command('finish', {})
    assert web.snapshot()['recording'] == 'finishing'
    web.publish(report('current', goals=(3, 2)), final=True)
    web.observe_match('new', 'playing')
    web.publish(report('new'), final=True)
    result = web.snapshot()['minibattle']
    assert result['status'] == 'finished'
    assert [m['score'] for m in result['matches']] == [[3, 2]]


def test_state_and_assets_have_no_cache_and_do_not_expose_files(web):
    status, headers, body = request(web)
    state = json.loads(body)
    assert status == 200
    assert state['token'] == web.token
    assert state['connected'] is False
    assert headers['Cache-Control'] == 'no-store'
    assert headers['X-Content-Type-Options'] == 'nosniff'
    (web.export / 'secret.txt').write_text('private', encoding='utf-8')
    for path in ('/secret.txt', '/../secret.txt', '/minibattles/current.json', '/tracker.lock'):
        assert request(web, path)[0] == 404


def test_host_origin_and_token_are_checked_before_mutation(web):
    assert request(web, headers={'Host': 'attacker.invalid'})[0] == 403
    assert request(web, '/api/command', 'POST', {'action': 'break'})[0] == 403
    assert post(web, {'action': 'break'}, **{'Origin': 'https://attacker.invalid'})[0] == 403
    assert post(web, {'action': 'break'}, **{'X-Tracker-Token': 'incorrect'})[0] == 403
    assert post(web, {'action': 'break'}, **{'Host': 'attacker.invalid'})[0] == 403
    assert web.snapshot()['minibattle']['status'] == 'active'
    assert post(web, {'action': 'break'})[0] == 200
    assert web.snapshot()['minibattle']['status'] == 'break'


def test_commands_switch_view_without_stopping_observations(web):
    web.connection(True, 'Подключено')
    web.publish(report(), {'счёт': {'команда_1': 2, 'команда_2': 1}})
    assert post(web, {'action': 'break'})[0] == 200
    web.publish(report(goals=(3, 1)))
    state = json.loads(request(web)[2])
    assert state['connected'] is True
    assert state['minibattle']['totals']['goals'] == [3, 1]
    assert state['minibattle']['status'] == 'break'
    assert post(web, {'action': 'resume'})[0] == 200
    assert post(web, {'action': 'reconnect'})[0] == 200
    assert web.reconnect_event.is_set()
    assert post(web, {'action': 'exit'})[0] == 200
    assert web.exit_event.is_set()


def test_bad_commands_are_reported_without_changing_series(web):
    identity = web.snapshot()['minibattle']['id']
    assert post(web, {'action': 'unknown'})[0] == 400
    assert post(web, ['break'])[0] == 400
    assert post(web, {'action': 'participants', 'participants': {'13': 'Игрок'}})[0] == 400
    assert post(web, {'action': 'title', 'title': 'x' * 17000})[0] == 400
    assert web.snapshot()['minibattle']['id'] == identity
    assert request(web, '/api/unknown', 'POST', {'action': 'break'},
                   {'X-Tracker-Token': web.token})[0] == 404


def test_publication_final_update_and_restart_replace_instead_of_append(tmp_path):
    app = TrackerWeb(tmp_path)
    try:
        app.publish(report())
        app.publish(report(goals=(3, 1)), final=True)
        app.publish(report(goals=(1, 0)))
        totals = app.snapshot()['minibattle']['totals']
        assert totals['matches'] == 1
        assert totals['completed'] == 1
        assert totals['goals'] == [3, 1]
    finally:
        app.close()
    restarted = TrackerWeb(tmp_path)
    try:
        assert restarted.snapshot()['minibattle']['totals']['goals'] == [3, 1]
        restarted.publish(report(goals=(4, 1)), final=True)
        assert restarted.snapshot()['minibattle']['totals']['goals'] == [4, 1]
    finally:
        restarted.close()


def test_second_writer_rejected_and_lock_released_on_close(tmp_path):
    first = TrackerWeb(tmp_path)
    try:
        with pytest.raises(RuntimeError, match='другим трекером'):
            TrackerWeb(tmp_path)
    finally:
        first.close()
    second = TrackerWeb(tmp_path)
    second.close()


def test_map_is_live_even_when_disk_replacement_fails_and_archive_is_busy(web, monkeypatch):
    import goal4
    from types import SimpleNamespace
    monitor = goal4.ЖивойМонитор.__new__(goal4.ЖивойМонитор)
    monitor.web = web
    monitor.н = SimpleNamespace(export=web.export)
    monitor.карта = {'доступна':True,'обновлено':1,'игроки':[],'мяч':{'x':100}}
    def locked_file(*args):
        raise PermissionError('test: file held by reader')
    monkeypatch.setattr(goal4.os, 'replace', locked_file)
    monitor._сохранить_карту()
    monitor.карта['мяч']['x'] = 200
    monitor._сохранить_карту()
    with web._lock:
        status,headers,body = request(web,'/positions_state.json')
    assert status == 200 and json.loads(body)['мяч']['x'] == 200
    assert headers['Cache-Control'] == 'no-store'


def test_slow_archive_does_not_block_capture_queue_or_map(web, monkeypatch):
    import threading
    entered,release = threading.Event(),threading.Event()
    original = web.store.update
    def slow_save(*args,**kwargs):
        entered.set()
        assert release.wait(5)
        return original(*args,**kwargs)
    monkeypatch.setattr(web.store,'update',slow_save)
    web.publish_live(report(),{'кадров':100})
    try:
        assert entered.wait(3)
        web.publish_live(report(goals=(3,1)),{'кадров':101},checkpoint=True)
        web.publish_live(report(goals=(4,1)),{'кадров':102})
        web.publish_positions({'доступна':True,'мяч':{'x':300}})
        assert json.loads(request(web,'/positions_state.json')[2])['мяч']['x'] == 300
    finally:
        release.set()
    web.close()  # Drain the queue before releasing the single-writer lock.
    assert web.store.snapshot()['totals']['goals'] == [4,1]
    assert json.loads((web.export/'current_match.json').read_text(encoding='utf-8'))['счёт']['команда_1'] == 4


def test_controller_team_swap_is_persisted(web):
    assert web.snapshot()['controller_teams_swapped'] is False
    status, _, body = post(web, {'action': 'swap_controller_teams'})
    assert status == 200
    assert json.loads(body)['controller_teams_swapped'] is True
    from minibattle import MiniBattleStore
    assert MiniBattleStore(web.export).snapshot()['rotation']['next_swapped'] is True
    assert post(web, {'action': 'swap_controller_teams'})[0] == 200
    assert web.snapshot()['controller_teams_swapped'] is False
