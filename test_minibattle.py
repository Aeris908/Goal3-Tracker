"""Mini-battle persistence, weighted aggregates and identity boundaries."""
import json

import pytest

from minibattle import MiniBattleStore


def report(uid="one", goals=(2, 1), seconds=(20, 80), passes=(10, 20)):
    return {"матч_uid": uid, "кадров": 100, "матч_номер": 1,
        "длительность_сек": sum(seconds), "команды": {"имена": ["Италия", "Германия"]},
        "счёт": {"команда_1": goals[0], "команда_2": goals[1]},
        "владение": {"секунды_команда_1": seconds[0], "секунды_команда_2": seconds[1]},
        "события": {"пасы": {"1": passes[0], "2": passes[1]}},
        "игроки": [{"пад": 1, "команда": 1, "пасы": passes[0], "голы": goals[0],
                    "отборы": 8, "потери": 3, "владение_сек": seconds[0]}],
        "голы": [{"ассистент": 1}],
        "смены_владения": [{"тип": "отбор", "пад": 1}, {"тип": "перехват", "пад": 1}]}


def test_environment_aggregates_reports_without_double_counting(tmp_path):
    store = MiniBattleStore(tmp_path)
    item = report()
    item['мяч'] = {'суперов': 2, 'суперы': [{'т': 4, 'название': 'супер $81', 'номер': '$81'}],
                    'по_времени': [{'состояние': 'электрический', 'секунд': 7}]}
    item['погода'] = {'по_значениям': [{'погода': 'Дождь', 'время_сек': 12}]}
    item['погодные_эффекты'] = {'молний': 3, 'смерчей': 1}
    store.update(item)
    store.update(item, final=True)
    second = report('two')
    second['погода'] = {'по_значениям': [{'погода': 'Дождь', 'время_сек': 8}]}
    store.update(second, final=True)
    environment = store.snapshot()['environment']
    assert environment['super_detections'] == 2
    assert len(environment['super_events']) == 1
    assert environment['weather_seconds']['Дождь'] == 20
    assert environment['ball_seconds']['электрический'] == 7
    assert environment['lightning'] == 3
    assert environment['tornadoes'] == 1


def test_repeated_snapshot_final_and_restart_do_not_double_count(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.update(report())
    store.update(report())
    store.update(report(), final=True)
    store.update(report(goals=(1, 0)))  # stale live snapshot must not regress final
    restarted = MiniBattleStore(tmp_path)
    snap = restarted.snapshot()
    assert snap["totals"]["matches"] == 1
    assert snap["totals"]["completed"] == 1
    assert snap["totals"]["goals"] == [2, 1]
    assert snap["totals"]["passes"] == [10, 20]
    restarted.update(report(goals=(3, 1)), final=True)
    assert restarted.snapshot()["totals"]["goals"] == [3, 1]


def test_side_rotation_counts_two_whole_matches_and_keeps_totals_with_the_team(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.command('participants', {'participants': {'1': 'Игрок А'}})
    first = report('first', goals=(1, 0))
    store.update(first, final=True)
    store.update(first, final=True)
    store.update(report('aborted', goals=(0, 0)))
    store.update({**report('partial', goals=(0, 0)), 'неполный': True}, final=True)
    assert store.snapshot()['rotation'] == {'completed': 1, 'remaining': 1, 'next_swapped': False}
    assert not store.sides_for_match('second')
    store.update(report('second', goals=(2, 0)), final=True)

    store = MiniBattleStore(tmp_path)
    assert not store.sides_for_match('second')
    assert store.sides_for_match('third')
    third = report('third', goals=(0, 3), passes=(2, 25))
    third['игроки'][0]['команда'] = 2
    third['игроки'][0]['голы'] = 3
    store.update(third)
    store.update(third, final=True)
    store.update(report('fourth', goals=(0, 4)), final=True)
    snap = store.snapshot()
    assert snap['rotation'] == {'completed': 4, 'remaining': 2, 'next_swapped': False}
    assert [entry['sides_swapped'] for entry in snap['matches'] if entry['final']] == [False, False, False, True, True]
    assert snap['totals']['wins'] == [4, 0]
    assert snap['totals']['goals'] == [10, 0]
    assert snap['totals']['passes'] == [85, 92]
    assert snap['matches'][-2]['score'] == [0, 3]  # original display order
    assert snap['players'][0]['name'] == 'Игрок А'
    assert snap['players'][0]['side'] == 1
    assert not store.sides_for_match('fifth')
    store.command('new', {'title': 'Следующая серия'})
    assert store.snapshot()['rotation'] == {'completed': 0, 'remaining': 2, 'next_swapped': False}


def test_weighted_possession_and_unavailable_accuracy(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.update(report(seconds=(10, 0)), final=True)
    store.update(report("two", seconds=(0, 90)), final=True)
    snap = store.snapshot()
    assert snap["totals"]["possession"] == [10.0, 90.0]
    assert snap["totals"]["pass_attempts"] is None
    assert snap["totals"]["pass_accuracy"] is None
    assert snap["players"][0]["interceptions"] == 2  # not player.отборы
    assert snap["players"][0]["assists"] == 2


def test_break_keeps_recording_finish_freezes_new_waits_for_next_match(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.update(report())
    store.command("break")
    store.update(report(goals=(3, 0)))
    assert store.snapshot()["status"] == "break"
    assert store.snapshot()["totals"]["goals"] == [3, 0]
    previous_id = store.snapshot()["id"]
    store.command("finish")
    store.update(report(goals=(5, 0)))
    assert store.snapshot()["totals"]["goals"] == [3, 0]
    with pytest.raises(ValueError):
        store.command("resume")
    store.command("new", {"title": "Следующая серия"})
    store.update(report(goals=(5, 0)), final=True)
    assert store.snapshot()["totals"]["matches"] == 0
    store.update(report("next"))
    assert store.snapshot()["totals"]["matches"] == 1
    assert (tmp_path / "minibattles" / previous_id / "minibattle.json").is_file()


def test_identity_is_explicit_and_final_bindings_stay_historical(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.command("participants", {"participants": {"1": {"id": "alice", "name": "Алиса"}}})
    store.update(report(), final=True)
    store.command("participants", {"participants": {"1": {"id": "bob", "name": "Борис"}}})
    store.update(report("two"))
    players = {p["id"]: p for p in store.snapshot()["players"]}
    assert players["alice"]["matches"] == 1
    assert players["bob"]["matches"] == 1
    # Nick collision does not merge explicit identities.
    store.command("participants", {"participants": {"1": {"id": "bob", "name": "Алиса"}}})
    assert len(store.snapshot()["players"]) == 2


def test_failed_series_switch_keeps_old_series_open(tmp_path, monkeypatch):
    import minibattle

    store = MiniBattleStore(tmp_path)
    old = store.data['id']
    original = minibattle._write

    def fail_pointer(path, value):
        if path.name == 'current.json':
            raise OSError('write failed')
        original(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(minibattle, '_write', fail_pointer)
        with pytest.raises(OSError, match='write failed'):
            store.command('new')
    assert store.snapshot()['id'] == old
    assert MiniBattleStore(tmp_path).snapshot()['status'] == 'active'
    store.command('new')
    assert store.snapshot()['id'] != old
    archive = json.loads((store.root / old / 'minibattle.json').read_text(encoding='utf-8'))
    assert archive['status'] == 'finished'


def test_replays_migrate_with_legacy_series_and_live_frames_checkpoint(tmp_path):
    store = MiniBattleStore(tmp_path)
    identity = store.data['id']
    path = store.root / identity / 'minibattle.json'
    store.update(report('old'), final=True)
    old_frames = [{'т': 17, 'счёт': [1, 0]}]
    legacy = json.loads(path.read_text(encoding='utf-8'))
    legacy['matches']['old']['report']['кадры_реплея'] = old_frames
    path.write_text(json.dumps(legacy, ensure_ascii=False), encoding='utf-8')

    store = MiniBattleStore(tmp_path)
    first = [{'т': 1}]
    second = [{'т': 1}, {'т': 2}]
    store.update({**report('live'), 'кадры_реплея': first}, checkpoint=False)
    store.update({**report('live'), 'кадры_реплея': second}, checkpoint=False)
    manifest = json.loads(path.read_text(encoding='utf-8'))
    assert all('кадры_реплея' not in item['report'] for item in manifest['matches'].values())
    assert store.replay_frames(identity, 'old', {}) == old_frames
    assert store.replay_frames(identity, 'live', {}) == second
    assert MiniBattleStore(tmp_path).replay_frames(identity, 'live', {}) == first
    store.update({**report('live'), 'кадры_реплея': second}, final=True)
    assert MiniBattleStore(tmp_path).replay_frames(identity, 'live', {}) == second


def test_corrupt_pointer_fails_without_overwriting_history(tmp_path):
    store = MiniBattleStore(tmp_path)
    identity = store.snapshot()["id"]
    path = tmp_path / "minibattles" / identity / "minibattle.json"
    path.write_text("invalid", encoding="utf-8")
    with pytest.raises(RuntimeError, match="восстановить"):
        MiniBattleStore(tmp_path)
    assert path.read_text(encoding="utf-8") == "invalid"


def test_explicit_same_person_across_pads_counts_match_once(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.command("participants", {"participants": {
        "1": {"id": "person", "name": "Игрок"},
        "3": {"id": "person", "name": "Игрок"}}})
    data = report()
    data["игроки"].append({"пад": 3, "команда": 1, "пасы": 5, "голы": 0})
    store.update(data)
    player = store.snapshot()["players"][0]
    assert player["matches"] == 1
    assert player["passes"] == 15
    assert player["pads"] == ["1", "3"]


def test_shot_percentages_use_totals_and_completed_goals_only(tmp_path):
    store = MiniBattleStore(tmp_path)
    first = report(goals=(1, 0))
    first["события"].update({"удары": {"1": 2}, "удары_в_створ": {"1": 1},
        "отборы": {"1": 4}, "подборы": {"1": 7}})
    first["владение"]["секунды"] = {"0": 3}
    store.update(first, final=True)
    second = report("two", goals=(1, 0))
    second["события"].update({"удары": {"1": 8}, "удары_в_створ": {"1": 1}})
    store.update(second)
    snap = store.snapshot()
    assert snap["totals"]["conversion"] == [20.0, None]
    assert snap["totals"]["shot_accuracy"] == [20.0, None]
    assert snap["totals"]["goals_per_completed_match"] == [1.0, 0.0]
    assert snap["totals"]["takeaways"] == [4, 0]
    assert snap["totals"]["recoveries"] == [7, 0]
    assert snap["totals"]["free_seconds"] == 3
    assert snap["players"][0]["takeaways"] == 2
    assert snap["players"][0]["shots"] is None


def test_tied_leaders_and_small_sample_threshold(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.command("participants", {"participants": {"1": "Алиса", "3": "Борис"}})
    data = report(goals=(0, 0), passes=(10, 0))
    data["игроки"].append({"пад": 3, "команда": 1, "пасы": 10, "голы": 0})
    store.update(data)
    facts = store.snapshot()["facts"]
    assert any("Алиса, Борис" in fact and "успешным передачам" in fact for fact in facts)
    assert not any("Лидеры по перехватам" in fact for fact in facts)


def test_restart_keeps_interrupted_observation_separate(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.update(report())
    restarted = MiniBattleStore(tmp_path)
    restarted.update(report("new-process-uid"))
    snap = restarted.snapshot()
    assert snap["totals"]["interrupted"] == 1
    assert snap["totals"]["current"] == 0
    assert snap["totals"]["completed"] == 0
    assert snap["totals"]["matches"] == 1
    assert snap["recovery_pending"] is True
    assert "прерванные" in snap["coverage_note"]


def test_recovery_skips_same_real_match_with_new_process_uid(tmp_path):
    original = MiniBattleStore(tmp_path)
    original.update(report("old-process-uid"))
    before = original.snapshot()["totals"]
    restarted = MiniBattleStore(tmp_path)
    assert restarted.snapshot()["totals"]["goals"] == before["goals"]
    assert restarted.snapshot()["totals"]["passes"] == before["passes"]
    restarted.update(report("new-process-uid", goals=(4, 1)))
    assert restarted.snapshot()["totals"]["goals"] == [2, 1]
    restarted.command("recover_next")
    assert restarted.snapshot()["recovery_pending"] is False
    assert restarted.snapshot()["waiting_for_next_match"] is True
    restarted.update(report("new-process-uid", goals=(5, 1)), final=True)
    assert restarted.snapshot()["totals"]["goals"] == [2, 1]
    restarted.update(report("real-next-match", goals=(1, 0)))
    snap = restarted.snapshot()
    assert snap["totals"]["goals"] == [3, 1]
    assert snap["totals"]["matches"] == 2
    assert snap["waiting_for_next_match"] is False


def test_recovery_clicked_before_connection_records_first_new_uid(tmp_path):
    original = MiniBattleStore(tmp_path)
    original.update(report("old"))
    restarted = MiniBattleStore(tmp_path)
    restarted.command("recover_next")
    restarted.update(report("new"))
    assert restarted.snapshot()["totals"]["matches"] == 2
    restarted.update(report("next"))
    assert restarted.snapshot()["totals"]["matches"] == 3


def test_blank_participant_unassigns_active_but_not_finalized_match(tmp_path):
    store = MiniBattleStore(tmp_path)
    store.command("participants", {"participants": {"1": "Алиса"}})
    store.update(report(), final=True)
    store.update(report("two"))
    store.command("participants", {"participants": {"1": ""}})
    snap = store.snapshot()
    assert "1" not in snap["participants"]
    assert {p["name"] for p in snap["players"]} == {"Алиса", "PAD 1 (не назначен)"}


def test_territory_weighted_by_active_grid_seconds_and_legacy_skipped(tmp_path):
    store = MiniBattleStore(tmp_path)
    first = report()
    first["территория"] = {"единица_сетки": "секунды наблюдения", "сетка": [[10]],
        "трети_по_сторонам": {"1": {"своя": 10, "центр": 20, "чужая": 70}},
        "половины": {"1": {"своя": 20, "чужая": 80}}}
    store.update(first, final=True)
    second = report("two")
    second["территория"] = {"единица_сетки": "секунды наблюдения", "сетка": [[40, 50]],
        "трети_по_сторонам": {"1": {"своя": 70, "центр": 20, "чужая": 10}},
        "половины": {"1": {"своя": 80, "чужая": 20}}}
    store.update(second, final=True)
    legacy = report("legacy")
    legacy["территория"] = {"сетка": [[10000]],
        "трети_по_сторонам": {"1": {"своя": 0, "центр": 0, "чужая": 100}}}
    store.update(legacy, final=True)
    totals = store.snapshot()["totals"]
    assert totals["territory"] == [{"own": 64, "center": 20, "opponent": 16}, None]
    assert totals["territory_seconds"] == [100, 0]
    assert totals["opponent_half"] == [26, None]
    assert totals["opponent_half_seconds"] == [26, None]
