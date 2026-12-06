"""Территория при потере WRAM, ошибке камеры и нерегулярном опросе."""
import pytest

import goal4
from test_core_bugs import make_frame


def wram_ball(x=512, y=192):
    data = bytearray(8192)
    for value, lo, hi in ((x, 0x18A0, 0x18C0), (y, 0x1900, 0x1920)):
        data[lo + 12] = value & 255
        data[hi + 12] = value >> 8
    return bytes(data)


def total_grid(state):
    return sum(map(sum, state.сетка))


def test_valid_wram_ignores_invalid_camera():
    state = goal4.СостояниеМатча()
    for t in (0, 0.1):
        state.обработать(make_frame(cam_x=65535), t, wram_ball())
    assert total_grid(state) == pytest.approx(0.1)
    assert state.пространство.samples['WRAM'] == 2
    assert state.трети['центр'] == pytest.approx(0.1)


def test_loss_and_recovery_keep_heatmap_units():
    state = goal4.СостояниеМатча()
    frame = make_frame()
    for t, wram in ((0, wram_ball()), (0.1, wram_ball()),
                    (0.2, None), (0.3, wram_ball())):
        state.обработать(frame, t, wram)
    assert total_grid(state) == pytest.approx(0.3)
    assert sum(state.трети.values()) == pytest.approx(0.3)
    assert state.пространство.report()['источник'] == 'смешанный'


def test_territory_weights_elapsed_time_instead_of_poll_count():
    state = goal4.СостояниеМатча()
    state.обработать(make_frame(cam_x=100), 0)
    state.обработать(make_frame(cam_x=100), 0.1)
    state.обработать(make_frame(cam_x=600), 0.5)
    assert state.трети['левая'] == pytest.approx(0.1)
    assert state.трети['правая'] == pytest.approx(0.4)
    assert total_grid(state) == pytest.approx(0.5)
