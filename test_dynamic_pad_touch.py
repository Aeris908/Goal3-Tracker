import goal4
from test_core_bugs import make_frame


def _positions(ball_x, receiver_x=10):
    players = [{"x": 100.0, "y": 0.0} for _ in range(12)]
    players[2] = {"x": float(receiver_x), "y": 0.0}
    return {"игроки": players, "мяч": {"x": float(ball_x), "y": 0.0}}


def test_wram_controller_map_handles_side_swap_and_reset():
    state = goal4.СостояниеМатча()
    wram = bytearray(8192)
    wram[0x1800:0x180C] = bytes([10, 1] + [0xFF] * 10)
    state._обновить_пады(bytes(8192), wram)
    assert state.пады_инициализированы
    assert state.пад_игрока(1, 5) == 1  # PAD 1 now controls object 10
    assert state.пад_игрока(2, 0) == 2  # PAD 2 controls object 1
    state.стороны_серии_переставлены = True
    assert state.пад_игрока(1, 5) == 1  # logical team order must not invert live WRAM
    assert state.пад_игрока(2, 0) == 2

    wram[0x1800:0x180C] = bytes(12)  # transient/unassigned table
    state._обновить_пады(bytes(8192), wram)
    assert not state.пады_инициализированы
    assert state._объект_для_пада == {}


def test_last_touch_counts_same_team_pass_after_free_ball_flight():
    state = goal4.СостояниеМатча()
    wram = bytes(8192)
    ram = bytearray(8192)
    ram[0x04D6] = 0
    state.пространство.frame = _positions(0)
    state._учесть_последнее_касание(ram, wram, 1.0)

    state.пространство.frame = _positions(10)
    state.мяч_ком = 0
    state._учесть_последнее_касание(ram, wram, 1.2)

    ram[0x04D6] = 2  # teammate object receives after the measured flight
    state.пространство.frame = _positions(10, receiver_x=11)
    state._учесть_последнее_касание(ram, wram, 1.5)

    assert state.пасы_команды[1] == 1
    assert state.игроки[1][0].пасы == 1
    assert state.игроки[1][1].приёмы == 1
    assert state.смены_владения[-1]["источник"].startswith("$04D6")


def test_last_touch_does_not_call_opponent_contact_a_pass():
    state = goal4.СостояниеМатча()
    wram = bytes(8192)
    ram = bytearray(8192)
    state.пространство.frame = _positions(0)
    state._учесть_последнее_касание(ram, wram, 1.0)
    state.пространство.frame = _positions(10)
    state.мяч_ком = 0
    state._учесть_последнее_касание(ram, wram, 1.2)

    ram[0x04D6] = 1  # opponent object
    state.пространство.frame = _positions(10)
    state._учесть_последнее_касание(ram, wram, 1.5)
    assert state.пасы_команды[1] == state.пасы_команды[2] == 0


def test_quick_counter_tackle_is_not_suppressed():
    state = goal4.СостояниеМатча()
    for t,team in [(1,1),(1.1,2),(1.2,1)]:
        state._учесть_владение_флаг(make_frame(poss=team),t,.1,{1:0,2:0})
    assert state.отборы_команды[1] == state.отборы_команды[2] == 1
    assert state.пасы_команды[1] == state.пасы_команды[2] == 0


def test_opponent_interception_then_counter_tackle_does_not_bridge_a_pass():
    state = goal4.СостояниеМатча()
    ram = bytearray(make_frame(poss=1))
    def step(t,team,ball,touch,slot=0):
        ram[:] = make_frame(poss=team)
        ram[0x04D6] = touch
        state._учесть_владение_флаг(ram,t,.1,{1:slot,2:0})
        state.пространство.frame = _positions(ball,receiver_x=20)
        state._учесть_последнее_касание(ram,bytes(8192),t)
    step(1,1,0,0)
    step(1.1,0,10,0)
    step(1.6,2,15,0)  # Flag proves opponent control, last-touch field still lags.
    step(1.7,1,20,2,slot=1)
    assert state.перехваты_команды[2] == 1
    assert state.отборы_команды[1] == 1
    assert state.пасы_команды[1] == 0
    assert [event['тип'] for event in state.смены_владения][-2:] == ['перехват','отбор']


def test_opponent_contact_without_observed_control_is_not_a_pass_or_tackle():
    state = goal4.СостояниеМатча()
    for t,team,ball,touch,slot in [(1,1,0,0,0),(1.1,0,10,0,0),(1.3,0,100,1,0),(1.4,1,20,2,1)]:
        ram = bytearray(make_frame(poss=team))
        ram[0x04D6] = touch
        state._учесть_владение_флаг(ram,t,.1,{1:slot,2:0})
        state.пространство.frame = _positions(ball,receiver_x=20)
        state._учесть_последнее_касание(ram,bytes(8192),t)
    assert state.пасы_команды[1] == 0
    assert state.отборы_команды[1] == 0
    assert state.смены_владения[-1]['тип'] == 'подбор'


def test_goal_uses_live_pad_map_instead_of_configuration(monkeypatch):
    state = goal4.СостояниеМатча()
    state.пады_инициализированы = True
    state._объект_для_пада = {3: 6}
    monkeypatch.setattr(state, "_автор_гола", lambda team, t: 1)
    state._записать_гол(2, 1.0)
    assert state.голы[-1]["пад_автора"] == 6
    assert state.голы[-1]["автор"] == "PAD 6"
    assert state.сводка()["голы_по_падам"]["6"] == 1
    assert state.сводка()["голы_по_падам"]["4"] == 0


def test_goal_does_not_invent_pad_for_unassigned_object(monkeypatch):
    state = goal4.СостояниеМатча()
    state.пады_инициализированы = True
    state._объект_для_пада = {0: 1}
    monkeypatch.setattr(state, "_автор_гола", lambda team, t: 1)
    state._записать_гол(2, 1.0)
    assert state.голы[-1]["пад_автора"] is None
    assert state.голы[-1]["автор"] == "не определён"


def test_team_swap_moves_all_pads_without_renumbering():
    state = goal4.СостояниеМатча()
    state.пады_инициализированы = True
    state._объект_для_пада = {obj: pad for pad, obj in enumerate([0,1,10,11,2,3,4,5,6,7,8,9], 1)}
    before = {(team,slot): state.пад_игрока(team,slot) for team in (1,2) for slot in range(6)}
    state.составы_переставлены = True
    for team in (1,2):
        for slot in range(6):
            assert state.пад_игрока(team,slot) == before[3-team,slot]
    state.составы_переставлены = False
    assert state.пад_игрока(1,0) == 1
