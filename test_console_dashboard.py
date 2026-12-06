from console_dashboard import lines
import goal4
from test_core_bugs import make_frame


def test_all_twelve_slots_fit_normal_console():
    state = goal4.СостояниеМатча()
    state.обработать(make_frame(), 0)
    result = lines(state.сводка(), {'totals': {}}, 99, 39)
    assert len(result) <= 39
    assert all(len(row) <= 99 for row in result)
    assert any('СОСТАВ 1' in row and 'СОСТАВ 2' in row for row in result)
    roster = [row for row in result if row.startswith('P')]
    assert len(roster) == 6
    assert all('│' in row and 'P' in row.split('│')[1] for row in roster)


def test_small_console_keeps_match_and_series_without_overflow():
    state = goal4.СостояниеМатча()
    result = lines(state.сводка(), {'totals': {'completed': 3}}, 79, 23)
    assert len(result) <= 23
    assert all(len(row) <= 79 for row in result)
    assert 'матчей 3' in '\n'.join(result)
    assert sum(row.startswith('P') and '│' in row for row in result) == 6
    assert 'КОМАНДА 1' in '\n'.join(result) and 'КОМАНДА 2' in '\n'.join(result)


def test_environment_and_super_counts_remain_visible():
    state = goal4.СостояниеМатча()
    live = state.сводка()
    live['погода']['погода'] = 'Дождь'
    live['мяч']['суперов'] = 4
    result = '\n'.join(lines(live, {'totals': {}, 'environment': {'super_detections': 27}}, 150, 40))
    assert 'Погода Дождь' in result
    assert 'суперы 4 матч / 27 серия' in result
