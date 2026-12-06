import json
from pathlib import Path

import goal4
from telemetry import FrameDecoder


def test_recorded_shootout_keeps_roster_and_counts_goals_without_extra_halves():
    state = goal4.СостояниеМатча()
    decoder = FrameDecoder()
    path = Path(__file__).parent / 'tests/fixtures/shootout_full_roster.jsonl'
    original = None
    for line in path.read_text(encoding='utf-8').splitlines():
        ram, wram, stamp = decoder.decode(json.loads(line))
        state.обработать(ram, stamp, wram)
        roster = {(team, slot): state.пад_игрока(team, slot)
                  for team in (1, 2) for slot in range(6)}
        if original is None:
            original = roster
        if state.серия_пенальти:
            assert roster == original
            assert state.фаза_json()['имя'] == 'Серия пенальти'
    assert state.счёт == (5, 8)
    assert len(state.таймы) == 1  # Attempts are not additional match periods.
    assert len(state.голы) == 7  # Two plus five converted attempts.
    assert all(g['пенальти'] and g['пад_автора'] is not None for g in state.голы)
    assert sum(state.сводка()['голы_по_падам'].values()) == 7
    assert len({p['пад'] for p in state.игроки_json()}) == 12


def test_tied_regulation_is_not_final_before_shootout():
    state = goal4.СостояниеМатча()
    state.счёт = (3, 3)
    state._закрытых_таймов = 1
    state.таймы[-1].голы.append({'команда': 1})
    state._закрыть_тайм(120)
    assert state._матч_завершён is False


def test_shootout_finishes_when_ban_changes_and_shootout_flag_clears():
    from test_core_bugs import make_frame

    state = goal4.СостояниеМатча()
    state._закрытых_таймов = 2
    frame = bytearray(make_frame(s1=5, s2=7, phase=0x00, clock_sec=5))
    frame[0x57] |= 0x20
    state.обработать(frame, 1)
    frame = bytearray(make_frame(s1=5, s2=8, phase=0x42, clock_sec=5, ban1=2))
    frame[0x57] |= 0x20
    state.обработать(frame, 2)
    assert not state.матч_доигран(при_смене=True)
    frame[0x57] &= ~0x20
    state.обработать(frame, 3)
    assert state.матч_доигран()
