"""Регрессионные и модульные тесты ядра Goal 4 Tracker (без эмулятора)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import goal4

ROOT = Path(__file__).resolve().parent


@pytest.fixture(autouse=True)
def _isolate_goal4_globals():
    old_pads = {1: list(goal4.ПАДЫ[1]), 2: list(goal4.ПАДЫ[2])}
    old_teams = dict(goal4.ИМЕНА_КОМАНД)
    old_gks = dict(goal4.ТЕКУЩИЕ_ВРАТАРИ)
    goal4.ТЕКУЩИЕ_ВРАТАРИ[1] = None
    goal4.ТЕКУЩИЕ_ВРАТАРИ[2] = None
    try:
        yield
    finally:
        goal4.ПАДЫ[1] = old_pads[1]
        goal4.ПАДЫ[2] = old_pads[2]
        goal4.ИМЕНА_КОМАНД.clear()
        goal4.ИМЕНА_КОМАНД.update(old_teams)
        goal4.ТЕКУЩИЕ_ВРАТАРИ[1] = old_gks.get(1)
        goal4.ТЕКУЩИЕ_ВРАТАРИ[2] = old_gks.get(2)


def _to_bcd(val: int) -> int:
    return ((val // 10) << 4) | (val % 10)


def make_frame(
    *,
    s1: int = 0,
    s2: int = 0,
    team1: int = 2,
    team2: int = 9,
    phase: int = 0x00,
    clock_sec: int | None = 120,
    poss: int = 0,
    near1: int = 0,
    near2: int = 0,
    dist1: int = 10,
    dist2: int = 10,
    cam_x: int = 352,
    cam_y: int = 64,
    ball_vx: float = 0.0,
    bank: int = 0x18,
    color: int = 0x00,
    surface: int = 0x00,
    weather: int = 0x00,
    wet_timer: int = 0,
    elec_timer: int = 0,
    super_num: int = goal4.СУПЕР_ОБЫЧНЫЙ,
    ban1: int = 0,
    ban2: int = 0,
) -> bytes:
    buf = bytearray(goal4.РАЗМЕР_ОЗУ)
    buf[goal4.СЧЁТ_1] = _to_bcd(s1)
    buf[goal4.СЧЁТ_2] = _to_bcd(s2)
    buf[goal4.НОМЕР_КОМАНДЫ_1] = team1 & 0x0F
    buf[goal4.НОМЕР_КОМАНДЫ_2] = team2 & 0x0F
    buf[goal4.ФАЗА] = phase & 0xFF

    if clock_sec is not None:
        mins, secs = divmod(max(0, clock_sec), 60)
        buf[goal4.ЧАСЫ_МИН] = _to_bcd(mins)
        buf[goal4.ЧАСЫ_СЕК_ДЕС] = secs // 10
        buf[goal4.ЧАСЫ_СЕК_ЕД] = secs % 10

    if poss == 1:
        buf[goal4.ФЛАГ_ВЛАДЕНИЯ_1] = goal4.БИТ_ВЛАДЕНИЯ
    elif poss == 2:
        buf[goal4.ФЛАГ_ВЛАДЕНИЯ_2] = goal4.БИТ_ВЛАДЕНИЯ

    buf[goal4.БЛИЖАЙШИЙ] = (near1 * 2) & 0xFF
    buf[goal4.БЛИЖАЙШИЙ_2] = (near2 * 2 + 1) & 0xFF
    buf[goal4.ДИСТАНЦИЯ] = dist1 & 0xFF
    buf[goal4.ДИСТАНЦИЯ_2] = dist2 & 0xFF

    cx = max(0, cam_x)
    cy = max(0, cam_y)
    buf[goal4.КАМЕРА_X] = cx & 0xFF
    buf[goal4.КАМЕРА_X + 1] = (cx >> 8) & 0xFF
    buf[goal4.КАМЕРА_Y] = cy & 0xFF
    buf[goal4.КАМЕРА_Y + 1] = (cy >> 8) & 0xFF

    fx = int(round(ball_vx * 256.0)) & 0xFFFF
    buf[goal4.МЯЧ_SPD_X_LO] = fx & 0xFF
    buf[goal4.МЯЧ_SPD_X_HI] = (fx >> 8) & 0xFF

    buf[goal4.БАНК_ФОНА] = bank & 0xFF
    buf[goal4.ЦВЕТ_ПОЛЯ] = color & 0xFF
    buf[goal4.ПОВЕРХНОСТЬ] = surface & 0xFF
    buf[goal4.ПОГОДА] = weather & 0xFF
    buf[goal4.МЯЧ_ТАЙМЕР_МОКРЫЙ] = wet_timer & 0xFF
    buf[goal4.МЯЧ_ТАЙМЕР_ЭЛЕКТРО] = elec_timer & 0xFF
    buf[goal4.МЯЧ_НОМЕР_СУПЕРА] = super_num & 0xFF

    buf[goal4.БАН_ИГРОКА_1] = ban1 & 0xFF
    buf[goal4.БАН_ИГРОКА_1 + 1] = (ban1 >> 8) & 0xFF
    buf[goal4.БАН_ИГРОКА_2] = ban2 & 0xFF
    buf[goal4.БАН_ИГРОКА_2 + 1] = (ban2 >> 8) & 0xFF
    return bytes(buf)


@pytest.mark.parametrize('raw', [0x0A, 0x1F, 0xA0, 0xFF])
def test_invalid_bcd_score_does_not_advance_match(raw):
    state = goal4.СостояниеМатча()
    assert state.обработать(make_frame(s1=1), 1.0)
    frame = bytearray(make_frame(s1=1))
    frame[goal4.СЧЁТ_1] = raw
    assert not state.обработать(bytes(frame), 2.0)
    assert state.счёт == (1, 0)
    assert state._пред_t == 1.0


def test_attract_demo_does_not_change_the_previous_match_or_seed_the_next():
    state = goal4.СостояниеМатча()
    archived = []
    state.при_завершении_матча = lambda match, _: archived.append((match.матч_uid, match.счёт))

    def raw(mode=0x42, screen=0, demo=False, **values):
        frame = bytearray(make_frame(**values))
        frame[goal4.РЕЖИМ_ИГРЫ] = mode
        frame[goal4.ЭКРАН_ИГРЫ] = screen
        frame[goal4.ФЛАГ_ДЕМОНСТРАЦИИ] = 0x80 if demo else 0
        return bytes(frame)

    assert not state.обработать(raw(2, demo=True, s1=8, poss=1), 0)
    assert not state.есть_данные_для_архива()
    assert not state.обработать(raw(2, screen=2, s1=8), 20)
    assert state.обработать(raw(clock_sec=120), 21)
    assert state.обработать(raw(clock_sec=119, poss=1), 22)
    assert state.обработать(raw(s1=1, phase=0x42, clock_sec=118), 23)
    old = state.матч_uid
    assert state.матч_номер == 1 and state.счёт == (1, 0)
    assert not state.обработать(raw(2, demo=True, s2=9, phase=0x42), 45)
    assert not state.обработать(raw(2, screen=2, s2=9), 65)
    assert state.матч_uid == old and state.счёт == (1, 0)
    assert state._сек_матча() == 2
    assert state.обработать(raw(clock_sec=120, poss=2), 66)
    assert state.матч_номер == 2 and state.матч_uid != old
    assert archived == [(old, (1, 0))]
    assert state.счёт == (0, 0) and not state.голы
    assert state._сек_матча() == 0


def test_bcd_score_9_to_10():
    st = goal4.СостояниеМатча()
    for i in range(15):
        st.обработать(make_frame(s1=9, clock_sec=120 - (i // 5)), i * 0.1)
    st.обработать(make_frame(s1=10, cam_x=704, clock_sec=116), 1.5)
    assert st.счёт == (10, 0)
    assert len(st.голы) == 1
    assert st.голы[0]["счёт_после"] == [10, 0]


def test_mid_match_attach_nonzero_initial_score():
    st = goal4.СостояниеМатча()
    for i in range(12):
        st.обработать(make_frame(s1=3, s2=1, clock_sec=90 - (i // 4)), 10.0 + i * 0.2)
    assert st.счёт == (3, 1)
    assert st.голы == []
    st.обработать(make_frame(s1=4, s2=1, cam_x=704, clock_sec=86), 12.6)
    assert st.счёт == (4, 1)
    assert len(st.голы) == 1
    rep = st.отчёт("тест")
    assert rep["таймы"][0]["счёт_до"] == [3, 1]
    assert rep["таймы"][0]["счёт_после"] == [4, 1]


def test_halftime_first_second_half_goal_and_end_log_period():
    st = goal4.СостояниеМатча()
    for i in range(15):
        st.обработать(make_frame(clock_sec=120 - i, cam_x=620, poss=1), i * 0.2)
    # 1st half whistle ($40) at clock 0:00
    st.обработать(make_frame(clock_sec=0, phase=0x40), 3.2)
    # Post-whistle menu ($00, clock 0:00) — must not swap sides yet or count territory
    for j in range(5):
        st.обработать(make_frame(clock_sec=0, phase=0x00, cam_x=64), 3.4 + j * 0.2)

    assert st.сторона[1] == "право"
    end_logs = [x for x in st.лог if x["тип"] == "тайм"]
    end_events = [x for x in st.журнал_событий if x["тип"] == "конец тайма"]
    assert end_logs[-1]["тайм"] == 1
    assert end_events[-1]["тайм"] == 1

    # Kickoff ($01) and start of 2nd half clock -> triggers deferred side swap
    st.обработать(make_frame(clock_sec=120, phase=0x01), 4.6)
    for k in range(25):
        st.обработать(
            make_frame(clock_sec=120 - (k // 2), phase=0x00, cam_x=100, poss=1),
            4.8 + k * 0.2,
        )
    assert st.сторона == {1: "лево", 2: "право"}
    swap_logs = [x for x in st.лог if x["тип"] == "сторона"]
    assert len(swap_logs) == 1 and swap_logs[0]["тайм"] == 2

    # First goal in 2nd half
    st.обработать(make_frame(s1=1, clock_sec=105, phase=0x42, cam_x=64), 10.0)
    assert len(st.голы) == 1
    assert st.голы[0]["тайм"] == 2
    rep = st.отчёт("тест")
    assert rep["таймов"] == 2
    assert rep["таймы"][1]["голы"][0]["тайм"] == 2


def test_unclosed_scoreless_second_half_finalized():
    st = goal4.СостояниеМатча()
    for i in range(15):
        st.обработать(make_frame(clock_sec=120 - i, cam_x=500, poss=1), i * 0.2)
    st.обработать(make_frame(s1=1, clock_sec=100, phase=0x00, cam_x=704), 3.2)
    st.обработать(make_frame(s1=1, clock_sec=0, phase=0x40), 3.4)
    st.обработать(make_frame(s1=1, clock_sec=120, phase=0x01), 3.6)
    for j in range(16):
        st.обработать(make_frame(s1=1, clock_sec=120 - j, phase=0x00, cam_x=200, poss=2), 3.8 + j * 0.2)

    assert st.текущий_тайм() == 2
    rep = st.отчёт("тест")
    assert rep["таймов"] == 2
    t2 = rep["таймы"][1]
    assert t2["номер"] == 2
    assert t2["длительность_сек"] >= 3.0
    assert t2["счёт_до"] == [1, 0]
    assert t2["счёт_после"] == [1, 0]
    assert t2["голов"] == 0


def test_post_whistle_menu_no_phantom_third_period_or_swap():
    st = goal4.СостояниеМатча()
    # Period 1
    for i in range(12):
        st.обработать(make_frame(clock_sec=120 - i, cam_x=400, poss=1), i * 0.2)
    st.обработать(make_frame(clock_sec=0, phase=0x40), 2.6)
    # Period 2
    st.обработать(make_frame(clock_sec=120, phase=0x01), 2.8)
    for i in range(15):
        st.обработать(make_frame(clock_sec=120 - i, cam_x=400, poss=2), 3.0 + i * 0.2)
    # End of Period 2 whistle
    st.обработать(make_frame(clock_sec=0, phase=0x40), 6.2)
    shot_before_menu = sum(st.удары.values())
    grid_before_menu = sum(sum(row) for row in st.сетка)
    # Full-time post-whistle menu stays at $00 / clock 0:00 for 5 seconds
    for j in range(25):
        st.обработать(
            make_frame(clock_sec=0, phase=0x00, cam_x=680, ball_vx=-10.0),
            6.4 + j * 0.2,
        )

    rep = st.отчёт("тест")
    assert rep["таймов"] == 2
    assert len(st.смены_стороны) == 2
    assert all(x["тайм"] == 2 for x in st.смены_стороны)
    assert rep["территория"]["сторона_атаки"] == {"1": "лево", "2": "право"}
    assert sum(st.удары.values()) == shot_before_menu
    assert sum(sum(row) for row in st.сетка) == grid_before_menu
    assert [x for x in st.лог if x["тип"] == "тайм"][-1]["тайм"] == 2


def test_stoppage_time_vs_pause_vs_kickoff_territory_and_shots():
    st = goal4.СостояниеМатча()
    # Normal play up to 0:00
    st.обработать(make_frame(clock_sec=1, phase=0x00, cam_x=350), 0.0)
    st.обработать(make_frame(clock_sec=0, phase=0x00, cam_x=350), 0.5)
    # Wait > 3s at 0:00 BEFORE $40 whistle -> clock stalled -> матчидёт becomes False, yet stoppage time!
    st.обработать(make_frame(clock_sec=0, phase=0x00, cam_x=500, ball_vx=9.0), 4.0)
    assert not st.матч_идёт
    assert sum(st.трети.values()) == 1.5
    assert st.удары[1] == 1

    # Pause phase ($80), kickoff ($01), celebration ($42) must NOT increment either territory or shots
    grid_before = sum(st.трети.values())
    shots_before = sum(st.удары.values())
    for idx, ph in enumerate((0x80, 0x01, 0x42), 1):
        st.обработать(make_frame(clock_sec=90 - idx, phase=ph, cam_x=600, ball_vx=10.0), 4.0 + idx * 0.5)
    # Frozen clock pause (> 2.5s at non-zero clock 90)
    st.обработать(make_frame(clock_sec=90, phase=0x00, cam_x=600), 6.0)
    grid_after_resume = sum(st.трети.values())
    shots_after_resume = sum(st.удары.values())
    st.обработать(make_frame(clock_sec=90, phase=0x00, cam_x=600, ball_vx=10.0), 9.0)
    assert not st.матч_идёт
    assert sum(st.трети.values()) == grid_after_resume
    assert sum(st.удары.values()) == shots_after_resume
    assert grid_after_resume == grid_before + 0.5
    assert shots_after_resume == shots_before


def test_full_match_reset_clears_match_state_keeps_session_and_bans():
    st = goal4.СостояниеМатча()
    st.установить_сторону1("лево")
    # Match 1
    for i in range(15):
        st.обработать(
            make_frame(
                s1=2, s2=1, clock_sec=120 - (i // 2), cam_x=150, poss=1,
                near1=2, bank=0x24, color=0x02, surface=0x23, weather=0x82,
                wet_timer=90, elec_timer=5, super_num=0x81,
                ban1=0x0004, ban2=0x0200,
            ),
            i * 0.3,
        )
    # Trigger halftime whistle ($40) to dirty _после_свистка and side state
    st.обработать(
        make_frame(
            s1=2, s2=1, clock_sec=0, phase=0x40, bank=0x24, color=0x02,
            surface=0x23, weather=0x82, wet_timer=90, elec_timer=5,
            ban1=0x0004, ban2=0x0200,
        ),
        5.0,
    )
    assert len(st.лог) > 0
    assert st.бан_1 == 0x0004 and st.бан_2 == 0x0200
    assert st.мяч_состояние == "электрический"
    assert st.поверхность_код == 0x23

    # Match 2 begins: score drops to 0:0, ban masks preserved, clean grass & dry normal ball
    st.обработать(
        make_frame(s1=0, s2=0, clock_sec=120, phase=0x00, cam_x=352, ban1=0x0004, ban2=0x0200),
        30.0,
    )
    assert st.счёт == (0, 0)
    assert len(st.сессия) == 1
    assert st.сессия[0]["счёт"] == [2, 1]
    assert st.бан_1 == 0x0004 and st.бан_2 == 0x0200
    assert len(st.бан_смены) == 1
    assert st.тайм_номер == 1
    assert len(st.таймы) == 1 and st.таймы[0].начало_т == 30.0
    assert st.сторона == {1: "лево", 2: "право"}
    assert st.сторона_подтверждена is True
    assert not st._после_свистка and not st._ожидает_свап_тайма
    assert st.мяч_состояние == "сухой"
    assert st.мяч_супер == goal4.СУПЕР_ОБЫЧНЫЙ
    assert st.банк_поля == 0x18 and st.цвет_поля == 0x00
    assert st.поверхность_код == 0x00
    assert st.погода_код == 0x00
    assert st.трети_по_сторонам[1]["своя"] == 0 and st.трети_по_сторонам[1]["чужая"] == 0
    assert st.трети_по_сторонам[1]["центр"] == 1
    assert sum(sum(r) for r in st.сетка) == 1
    assert st.смены_поля == []
    assert st.смены_мяча == []
    assert st.смены_стороны == []
    assert st.лог == []
    assert goal4.ТЕКУЩИЕ_ВРАТАРИ == {1: None, 2: None}


def test_free_ball_classification_for_teammates_opponents_and_gk():
    st = goal4.СостояниеМатча()
    goal4.ТЕКУЩИЕ_ВРАТАРИ[1] = 5

    # Teammate pass (<= 3.0s)
    st.обработать(make_frame(clock_sec=120, poss=1, near1=0), 0.0)
    st.обработать(make_frame(clock_sec=119, poss=0), 1.0)
    st.обработать(make_frame(clock_sec=118, poss=1, near1=2), 2.5)
    assert st.смены_владения[-1]["тип"] == "пас"

    # Teammate long free ball (> 3.0s) -> loose ball ("подбор")
    st.обработать(make_frame(clock_sec=117, poss=0), 3.0)
    st.обработать(make_frame(clock_sec=114, poss=1, near1=4), 6.5)
    assert st.смены_владения[-1]["тип"] == "подбор"

    # Opponent long free ball (> 3.0s) -> loose ball ("подбор"), NOT tackle
    st.обработать(make_frame(clock_sec=113, poss=0), 7.0)
    st.обработать(make_frame(clock_sec=110, poss=2, near2=2), 10.6)
    assert st.смены_владения[-1]["тип"] == "подбор"
    assert st.отборы_команды[2] == 0
    assert st.подборы_команды[2] == 1

    # Opponent direct strip (<= 0.35s, 0.0s flight) -> tackle ("отбор")
    st.обработать(make_frame(clock_sec=109, poss=1, near1=0), 11.0)
    assert st.смены_владения[-1]["тип"] == "отбор"

    # Opponent interception (0.35..3.0s) -> "перехват"
    st.обработать(make_frame(clock_sec=108, poss=0), 14.0)
    st.обработать(make_frame(clock_sec=107, poss=2, near2=1), 15.0)
    assert st.смены_владения[-1]["тип"] == "перехват"

    # GK catch -> "вратарь забрал"
    st.обработать(make_frame(clock_sec=106, poss=0), 16.0)
    st.обработать(make_frame(clock_sec=105, poss=1, near1=5), 16.5)
    assert st.смены_владения[-1]["тип"] == "вратарь забрал"
    assert st.вратарь_забрал[1] == 1


def test_relative_thirds_and_normalized_player_depth():
    st = goal4.СостояниеМатча()
    st.установить_сторону1("лево")
    # 1st half (Team 1 attacks LEFT): slot 0 near opponent left goal (camX=120),
    # slot 1 deeper near right goal (camX=600)
    for i in range(25):
        st.обработать(make_frame(clock_sec=120 - (i // 3), cam_x=120, near1=0), i * 0.2)
    for i in range(25, 50):
        st.обработать(make_frame(clock_sec=110 - (i // 3), cam_x=600, near1=1), i * 0.2)

    assert st.трети_по_сторонам[1]["чужая"] == pytest.approx(4.8)
    assert st.трети_по_сторонам[1]["своя"] == pytest.approx(5.0)
    assert st.трети_по_сторонам[2]["своя"] == pytest.approx(4.8)
    assert st.трети_по_сторонам[2]["чужая"] == pytest.approx(5.0)

    # Swap sides at halftime -> Team 1 now attacks RIGHT; keep forward slot 0 near right goal (600)
    st.обработать(make_frame(clock_sec=0, phase=0x40), 10.2)
    st.обработать(make_frame(clock_sec=120, phase=0x01), 10.4)
    for i in range(25):
        st.обработать(make_frame(clock_sec=120 - (i // 3), cam_x=600, near1=0), 10.6 + i * 0.2)
    for i in range(25):
        st.обработать(make_frame(clock_sec=110 - (i // 3), cam_x=120, near1=1), 15.6 + i * 0.2)

    assert st.позиция(1, 0) == "нападающий"
    assert st.позиция(1, 1) == "защитник 1"


def test_json_units_rules_limitations_and_out_parent_mkdir(tmp_path):
    st = goal4.СостояниеМатча()
    st.обработать(make_frame(clock_sec=120, poss=1, near1=0), 0.0)
    st.обработать(make_frame(clock_sec=119, poss=1, near1=0), 1.0)
    st.обработать(make_frame(clock_sec=118, poss=2, near2=0), 2.0)

    out_json = tmp_path / "nested" / "sub" / "custom_report.json"
    export_dir = tmp_path / "out_dir"
    rep = goal4.сохранить_результаты(
        st, "тест", None, export_dir, "юнит-тест", "К1", "К2",
        отчёт_путь=out_json,
    )
    assert out_json.is_file()
    вл = rep["владение"]
    assert вл["секунды_команда_1"] == вл["секунды"]["1"]
    assert вл["секунды_команда_2"] == вл["секунды"]["2"]
    assert вл["процент_по_секундам_1"] + вл["процент_по_секундам_2"] == pytest.approx(100.0, abs=0.2)
    assert "фол" in rep["события"]["правила"]
    assert "$7880–$799F" in rep["ограничения"][1]
    assert "$00" in rep["территория"]["примечание"]


def _replay_jsonl(path: Path, *, swap_sides: bool = True) -> dict:
    goal4.загрузить_имена(ROOT / "teams.json")
    goal4.загрузить_пады(ROOT / "pads.json")
    st = goal4.СостояниеМатча()
    st.автосвап_сторон = swap_sides
    mem = bytearray(goal4.РАЗМЕР_ОЗУ)
    for line in path.open(encoding="utf-8"):
        if not line.strip():
            continue
        rec = json.loads(line)
        for k, v in rec.get("д", {}).items():
            mem[int(k, 16)] = v
        st.обработать(bytes(mem), float(rec.get("т", 0.0)))
    return st.отчёт("тест")


def test_regression_recorded_matches_10_0_and_0_4():
    rep_10_def = _replay_jsonl(ROOT / "export" / "ram_deltas_10-0.jsonl", swap_sides=True)
    assert rep_10_def["счёт"]["строка"] == "10 - 0"
    assert rep_10_def["таймов"] == 2
    assert rep_10_def["владение"]["команда_1"] == 54.2
    assert rep_10_def["владение"]["команда_2"] == 45.8
    assert rep_10_def["территория"]["сторона_атаки"] == {"1": "лево", "2": "право"}
    assert [g["тайм"] for g in rep_10_def["голы"]] == [1, 1, 1, 2, 2, 2, 2, 2, 2, 2]
    assert [x for x in rep_10_def["ход_матча"] if x["тип"] == "тайм"][-1]["тайм"] == 2

    rep_10_noswap = _replay_jsonl(ROOT / "export" / "ram_deltas_10-0.jsonl", swap_sides=False)
    assert rep_10_noswap["события"]["удары"] == {"1": 45, "2": 6}
    assert rep_10_noswap["события"]["сейвы"] == {"1": 3, "2": 17}
    by_pad = {p["пад"]: p for p in rep_10_noswap["игроки"]}
    assert by_pad[5]["позиция"] == "нападающий"
    assert by_pad[3]["вратарь"] is True and by_pad[4]["вратарь"] is True

    rep_0_4 = _replay_jsonl(ROOT / "export" / "ram_deltas_0-4.jsonl", swap_sides=True)
    assert rep_0_4["счёт"]["строка"] == "0 - 4"
    assert rep_0_4["таймов"] == 2
    assert rep_0_4["владение"]["команда_1"] == 54.4
    assert rep_0_4["владение"]["команда_2"] == 45.6
    assert [g["тайм"] for g in rep_0_4["голы"]] == [1, 1, 2, 2]
    assert [x for x in rep_0_4["ход_матча"] if x["тип"] == "тайм"][-1]["тайм"] == 2
