"""Dashboard collection continuity and full reports for offline match review."""
import json

import goal4
from test_core_bugs import make_frame
from test_spatial_territory import wram_ball


def test_archive_readiness_before_first_possession():
    state = goal4.СостояниеМатча()
    assert state.есть_данные_для_архива() is False
    state.кадры_флага[1] = 1
    assert state.есть_данные_для_архива() is True


def test_reconnect_keeps_same_match_and_counters(tmp_path, monkeypatch):
    class Connection:
        def __init__(self, **kwargs):
            pass
        def подключиться(self, *args, **kwargs):
            pass
        def дождаться_базы(self):
            pass
        def остановить(self):
            pass

    seen = []
    class Monitor:
        def __init__(self, connection, state, options):
            self.state = state
            seen.append(state)
        def запустить(self):
            t = (self.state._пред_t or 0) + 0.1
            self.state.обработать(make_frame(clock_sec=119), t)

    class Web:
        def connection(self, *args):
            pass

    monkeypatch.setattr(goal4.rt, 'Подключение', Connection)
    monkeypatch.setattr(goal4, 'ЖивойМонитор', Monitor)
    options = goal4._разобрать_аргументы(['--export', str(tmp_path), '--no-netplay', '--no-wait'])
    options._web = Web()
    goal4._живой_сбор(options)
    uid = seen[0].матч_uid
    goal4._живой_сбор(options)
    assert seen[0] is seen[1]
    assert seen[1].матч_uid == uid
    assert seen[1].кадров == 2
    assert seen[1]._пред_t == 0.2


def test_full_report_retains_replay_and_spatial_data(tmp_path):
    state = goal4.СостояниеМатча()
    for stamp in (0, 0.1, 0.2):
        state.обработать(make_frame(), stamp, wram_ball())
    result = goal4.сохранить_результаты(state, 'тест', None, tmp_path, 'запись', '', '')
    saved = json.loads((tmp_path / 'match_report.json').read_text(encoding='utf-8'))
    assert saved['версия_схемы'] == 2
    assert len(saved['кадры_реплея']) == len(state.кадры_реплея) > 0
    assert saved['пространство']['кадры_источников']['WRAM'] == 3
    assert saved['достоверность']
    assert (tmp_path / 'match_replay.html').is_file()
    assert result['матч_uid'] == saved['матч_uid']


def test_render_without_console_still_publishes_live_roster(monkeypatch):
    from types import SimpleNamespace
    from test_minibattle import report
    captured = []
    monitor = goal4.ЖивойМонитор.__new__(goal4.ЖивойМонитор)
    monitor.web = SimpleNamespace(publish=lambda *args, **kwargs: captured.append(args))
    monitor.сост = SimpleNamespace(есть_данные_для_архива=lambda:True,
        отчёт=lambda *args:report(), _матч_завершён=False)
    monitor.нетплей = None
    monitor.карта = {'игроки':[{'команда':1,'пад':1,'ник':'Игрок','контроллер':'человек'}]}
    with monkeypatch.context() as patch:
        patch.setattr(goal4.sys, 'stdout', None)
        monitor._отрисовать({'кадров':100}, True)
    assert captured[0][1]['карта'] == monitor.карта


def test_pythonw_entry_creates_log_streams(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    import pytest
    interpreter = Path(sys.executable).with_name('pythonw.exe')
    if not interpreter.is_file():
        pytest.skip('Windows pythonw required')
    root = Path(__file__).resolve().parent
    entry = tmp_path / 'goal4_exe.py'
    entry.write_text((root / 'goal4_exe.py').read_text(encoding='utf-8'), encoding='utf-8')
    code = f"import sys,runpy; sys.path.insert(0,{str(root)!r}); assert sys.stdout is None; runpy.run_path({str(entry)!r},run_name='test_launcher'); sys.stdout.write('hidden-launch-ok'); sys.stdout.flush()"
    result = subprocess.run([str(interpreter), '-c', code], timeout=20)
    assert result.returncode == 0
    assert 'hidden-launch-ok' in (tmp_path / 'export/tracker.log').read_text(encoding='utf-8')
