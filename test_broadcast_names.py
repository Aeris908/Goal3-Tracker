import json

from minibattle import MiniBattleStore
from test_minibattle import report
import pytest


def live_name(name):
    return {'карта': {'игроки': [{'пад':1,'ник':name,'команда':1,'контроллер':'человек'}]}}


def test_manual_nickname_survives_late_auto_updates_and_restart(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.observe_names(live_name(''))
    assert store.snapshot()['participants'] == {}
    store.command('participants', {'participants': {'1':'Мой ник'}})
    identity = store.snapshot()['participants']['1']['id']
    store.observe_names(live_name('Авто пришло позже'))
    store.update(report())
    assert store.snapshot()['players'][0]['name'] == 'Мой ник'
    restored = MiniBattleStore(tmp_path)
    restored.observe_names(live_name('Ещё один автоматический ник'))
    binding = restored.snapshot()['participants']['1']
    assert binding['name'] == 'Мой ник'
    assert binding['name_source'] == 'manual'
    assert binding['id'] == identity
    restored.command('new', {'title':'Следующая серия'})
    assert restored.snapshot()['participants'] == {}
    restored.observe_names(live_name('Автоматический ник в новой серии'))
    assert restored.snapshot()['participants']['1']['name'] == 'Автоматический ник в новой серии'


def test_auto_names_fill_missing_slots_and_preserve_final_history(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.observe_names(live_name('Авто'))
    store.update(report(), final=True)
    identity = store.snapshot()['participants']['1']['id']
    store.observe_names(live_name('Обновлённый авто'))
    assert store.snapshot()['participants']['1']['name'] == 'Обновлённый авто'
    assert store.snapshot()['participants']['1']['id'] == identity
    assert store.snapshot()['players'][0]['name'] == 'Авто'
    store.command('participants', {'participants': {'1':'Ручной'}})
    store.observe_names(live_name('Не затирать'))
    assert store.snapshot()['participants']['1']['name'] == 'Ручной'


def test_interrupted_match_keeps_its_names_during_edits_and_late_final(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.observe_names(live_name('Исходный'))
    store.update(report('old'))
    store.update(report('new'))
    store.observe_names(live_name('Авто'))
    store.command('participants', {'participants': {'1': 'Ручной'}})
    store.update(report('old'), final=True)
    assert store.data['matches']['old']['bindings']['1']['name'] == 'Исходный'
    assert store.data['matches']['new']['bindings']['1']['name'] == 'Ручной'


def test_side_names_are_persistent_and_independent_of_match_teams(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.command('side_names', {'names':[' Левые ', 'Правые']})
    store.update(report())
    second = report('two')
    second['команды']['имена'] = ['Япония','Италия']
    store.update(second)
    assert MiniBattleStore(tmp_path).snapshot()['side_names'] == ['Левые','Правые']
    with pytest.raises(ValueError):
        store.command('side_names', {'names':['Сломать']})
    assert store.snapshot()['side_names'] == ['Левые','Правые']
    identity = store.snapshot()['id']
    store.command('new')
    assert store.snapshot()['side_names'] == ['', '']
    old = json.loads((store.root / identity / 'minibattle.json').read_text(encoding='utf-8'))
    assert old['side_names'] == ['Левые','Правые']
