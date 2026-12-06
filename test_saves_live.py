"""Goalkeeper deflections remain saves even without a possession flag."""
import pytest
import goal4


@pytest.fixture(autouse=True)
def restore_globals():
    keepers = dict(goal4.ТЕКУЩИЕ_ВРАТАРИ)
    pads = {k:list(v) for k,v in goal4.ПАДЫ.items()}
    yield
    goal4.ТЕКУЩИЕ_ВРАТАРИ.update(keepers)
    goal4.ПАДЫ.update(pads)


def state_at_reflection(distance=12):
    state = goal4.СостояниеМатча()
    state.фаза_код = 0
    state.матч_идёт = True
    state._точный_створ = True
    state._створ_ком = 1
    state._створ_т = 0.5
    state._скорость_история.extend([(1.0, 15.625), (1.033, -2.07421875)])
    players = [{'x':400.,'y':192.,'z':0.} for _ in range(12)]
    players[11] = {'x':861.,'y':202.,'z':0.}
    state.пространство.previous = {'игроки':players, 'мяч':{'x':861.-distance,'y':202.,'z':8.}}
    state.пространство.frame = {'игроки':players, 'мяч':{'x':845.,'y':201.,'z':17.5}}
    return state


def test_keeper_reflection_without_possession_counts_once():
    state = state_at_reflection()
    state._учесть_удар(-2.07421875, 1.033, {})
    assert state.сейвы[2] == 1
    assert state._створ_ком == 0
    state._учесть_удар(-2.07421875, 1.066, {})
    assert state.сейвы[2] == 1


def test_field_block_far_from_keeper_is_not_a_save():
    state = state_at_reflection(distance=250)
    state._учесть_удар(-2.07421875, 1.033, {})
    assert state.сейвы[2] == 0


def test_no_pending_shot_and_timeout_do_not_invent_saves():
    state = state_at_reflection()
    state._створ_ком = 0
    state._учесть_удар(-2.07421875, 1.033, {})
    assert sum(state.сейвы.values()) == 0
    state._створ_ком = 1
    state._точный_створ = True
    state._закрыть_створ(3)
    assert sum(state.сейвы.values()) == 0


def test_exact_objects_do_not_turn_nearest_field_player_into_keeper():
    state = state_at_reflection()
    goal4.ТЕКУЩИЕ_ВРАТАРИ.update({1:0, 2:4})
    assert state.вратарь(1) == state.вратарь(2) == 5
