"""Тесты автосохранения матчей в архив и полной расшифровки хода матча."""

from __future__ import annotations

import json
from pathlib import Path

import goal4
import match_archive
from test_core_bugs import make_frame

ROOT = Path(__file__).resolve().parent


def _сыграть_тайм(st: goal4.СостояниеМатча, t0: float, *, s1: int, s2: int,
                  team1: int, team2: int, ban1: int = 0, ban2: int = 0,
                  start_s1: int = 0, start_s2: int = 0,
                  pause_at_start: bool = False) -> float:
    """Симулировать короткий полноценный тайм (разводка -> игра -> свисток $40)."""
    st.обработать(make_frame(
        s1=start_s1, s2=start_s2, team1=team1, team2=team2, clock_sec=120, phase=0x01,
        ban1=ban1, ban2=ban2,
    ), t0)
    if pause_at_start:
        st.обработать(make_frame(
            s1=start_s1, s2=start_s2, team1=team1, team2=team2, clock_sec=120, phase=0x80,
            ban1=ban1, ban2=ban2,
        ), t0 + 0.5)
    t = t0 + 1.0
    for idx in range(6):
        poss = 1 if idx % 2 == 0 else 2
        cur_s1 = s1 if idx >= 3 else start_s1
        cur_s2 = s2 if idx >= 4 else start_s2
        st.обработать(make_frame(
            s1=cur_s1, s2=cur_s2, team1=team1, team2=team2,
            clock_sec=max(1, 118 - idx * 15), phase=0x00,
            poss=poss, near1=2, near2=4, cam_x=(480 if poss == 1 else 220),
            weather=(0x82 if idx == 2 else 0x00),
            ban1=ban1, ban2=ban2,
        ), t)
        t += 0.6
    # финальный свисток тайма ($40)
    st.обработать(make_frame(
        s1=s1, s2=s2, team1=team1, team2=team2, clock_sec=0, phase=0x40,
        ban1=ban1, ban2=ban2,
    ), t + 0.5)
    return t + 1.0


def test_capture_rotates_after_second_finish_and_before_new_match_frames(tmp_path):
    from tracker_web import TrackerWeb

    options = goal4._разобрать_аргументы(['--export', str(tmp_path), '--no-autosave'])
    app = TrackerWeb(tmp_path)
    options._web = app
    st = goal4.СостояниеМатча()
    goal4.ЖивойМонитор(None, st, options)
    try:
        t = _сыграть_тайм(st, 0, s1=1, s2=0, team1=2, team2=9)
        t = _сыграть_тайм(st, t, start_s1=1, s1=2, s2=0, team1=2, team2=9)
        first = st.матч_uid
        t = _сыграть_тайм(st, t, s1=0, s2=0, team1=4, team2=8)
        t = _сыграть_тайм(st, t, s1=0, s2=0, team1=4, team2=8)
        second = st.матч_uid
        # A tied score can go into extra time, so only the next match confirms it.
        assert app.snapshot()['minibattle']['rotation']['completed'] == 1
        assert not st.стороны_серии_переставлены
        st.обработать(make_frame(team1=7, team2=5, phase=0x01), t)
        assert st.матч_uid not in (first, second)
        assert st.стороны_серии_переставлены
        assert app.snapshot()['minibattle']['rotation']['completed'] == 2
        assert not app.store.sides_for_match(second)
    finally:
        app.close()


def test_minibattle_autosave_2_1_then_0_0_then_ban_0_0(tmp_path):
    архив = match_archive.АрхивМатчей(tmp_path)
    st = goal4.СостояниеМатча()

    def on_finish(m: goal4.СостояниеМатча, reason: str) -> None:
        rep = m.отчёт(reason, None, "тест минибатла")
        k1, k2 = goal4.имена_команд(rep, "К1", "К2")
        архив.сохранить_матч(
            rep, k1, k2,
            рендер_html=goal4.report_html,
            заголовок_программы="Goal 4 Tracker 1.0",
        )

    st.при_завершении_матча = on_finish

    # Матч 1: 2:1 (команды 2 и 9)
    t = 0.0
    t = _сыграть_тайм(st, t, s1=1, s2=0, team1=2, team2=9, ban1=0x0000, ban2=0x0000)
    t = _сыграть_тайм(st, t, start_s1=1, start_s2=0, s1=2, s2=1, team1=2, team2=9, ban1=0x0000, ban2=0x0000)
    assert st.матч_номер == 1

    # Матч 2: 0:0 (счёт упал с 2:1 -> 0:0, бан прибавился, команды 3 и 5)
    t = _сыграть_тайм(st, t + 5.0, s1=0, s2=0, team1=3, team2=5, ban1=0x0004, ban2=0x0200)
    t = _сыграть_тайм(st, t, s1=0, s2=0, team1=3, team2=5, ban1=0x0004, ban2=0x0200)
    assert st.матч_номер == 2

    # Матч 3: 0:0 -> 0:0 (команды 7 и 8 + смена бана + часы 2:00)
    st.обработать(make_frame(
        s1=0, s2=0, team1=7, team2=8, clock_sec=0, phase=0x40,
        ban1=0x000C, ban2=0x0220,
    ), t + 2.0)
    t = _сыграть_тайм(st, t + 5.0, s1=0, s2=0, team1=7, team2=8, ban1=0x000C, ban2=0x0220)
    t = _сыграть_тайм(st, t, s1=0, s2=0, team1=7, team2=8, ban1=0x000C, ban2=0x0220)
    assert st.матч_номер == 3

    # Финализируем 3-й матч на остановке
    on_finish(st, "Ctrl+C")

    session_data = json.loads((tmp_path / "matches" / "session.json").read_text(encoding="utf-8"))
    assert len(session_data) == 3
    assert [r["матч_номер"] for r in session_data] == [1, 2, 3]
    assert [r["счёт"] for r in session_data] == [[2, 1], [0, 0], [0, 0]]
    assert [r["команда_1"] for r in session_data] == [2, 3, 7]
    assert [r["команда_2"] for r in session_data] == [9, 5, 8]

    # У 2-го и 3-го матчей время отсчитано от 0.0 (не тащит таймер 1-го матча)
    rep2 = json.loads((tmp_path / "matches" / session_data[1]["папка"] / "match_report.json").read_text(encoding="utf-8"))
    assert 1.0 <= rep2["длительность_сек"] < 20.0
    assert rep2["ход_матча"][0]["т"] < 5.0

    log_txt = (tmp_path / "matches" / session_data[0]["папка"] / "match_log.txt").read_text(encoding="utf-8")
    for marker in (
        "1. СРЕДА, ПОГОДА, МЯЧ И NETPLAY",
        "2. КОМАНДЫ И ТАЙМЫ",
        "3. ГОЛЫ И ИНЦИДЕНТЫ",
        "4. ИГРОКИ (12)",
        "5. ПОЛНАЯ ХРОНОЛОГИЯ МАТЧА",
    ):
        assert marker in log_txt

    index_html = (tmp_path / "matches" / "index.html").read_text(encoding="utf-8")
    for rec in session_data:
        assert f"{rec['папка']}/match_report.html" in index_html
        assert f"{rec['папка']}/match_log.txt" in index_html


def test_no_false_0_0_reset_on_halftime_pause_or_overtime():
    archived = []
    st = goal4.СостояниеМатча()
    st.при_завершении_матча = lambda m, r: archived.append((m.матч_номер, m.счёт))

    # 1-й тайм 0:0, пауза, овертайм перед свистком
    t = _сыграть_тайм(st, 0.0, s1=0, s2=0, team1=2, team2=9, pause_at_start=True)
    assert st.матч_номер == 1
    assert archived == []

    # 2-й тайм 0:0 (с той же парой команд и тем же баном!) — ложного сброса быть не должно
    st.обработать(make_frame(s1=0, s2=0, team1=2, team2=9, clock_sec=120, phase=0x01), t + 0.5)
    assert st.матч_номер == 1
    assert archived == []
    st.обработать(make_frame(s1=0, s2=0, team1=2, team2=9, clock_sec=0, phase=0x00), t + 3.0)
    assert st.матч_номер == 1
    assert archived == []


def test_post_whistle_live_autosave_and_restart_append(tmp_path):
    frames = []
    t = 0.0
    # Короткий матч из 2 таймов + 3.5 сек на финальном свистке
    for half in (1, 2):
        frames.append((t, make_frame(s1=1 if half == 2 else 0, s2=0, clock_sec=120, phase=0x01)))
        for k in range(5):
            t += 0.5
            frames.append((t, make_frame(s1=1 if half == 2 else 0, s2=0, clock_sec=119 - k, phase=0x00, poss=1)))
        t += 0.6
        frames.append((t, make_frame(s1=1 if half == 2 else 0, s2=0, clock_sec=0, phase=0x40)))
        t += 0.6
    # Зависаем на пост-свистке (появится триггер >3 сек после 2-го тайма)
    frames.append((t + 4.0, make_frame(s1=1, s2=0, clock_sec=0, phase=0x40, ban1=0x0004)))

    class FakeConn:
        def __init__(self, seq):
            self.seq = list(seq)
            self.i = 0

        def прочитать_wram(self):
            raise RuntimeError("no wram")

        def прочитать_кадр(self):
            val = self.seq[min(self.i, len(self.seq) - 1)][1]
            self.i += 1
            return val

        def процесс_жив(self):
            return self.i < len(self.seq)

    # Имитируем прохождение времени через FakeConn + прямой вызов в ЖивойМонитор
    cfg = goal4._разобрать_аргументы([
        "--export", str(tmp_path), "--no-netplay", "--plain", "--no-html",
        "--rate", "1000", "--team1", "Спартак", "--team2", "Динамо",
    ])
    cfg.stop_file = None
    st = goal4.СостояниеМатча()
    mon = goal4.ЖивойМонитор(FakeConn(frames), st, cfg)
    for ts, fr in frames[:-1]:
        st.обработать(fr, ts)
    # Имитируем проверку пост-свисткового окна на последнем кадре через _архивировать_завершённый
    st.обработать(frames[-1][1], frames[-1][0])
    assert st._матч_завершён is True
    mon._архивировать_завершённый(st, "после финального свистка")

    sess1 = json.loads((tmp_path / "matches" / "session.json").read_text(encoding="utf-8"))
    assert len(sess1) == 1

    # Второй запуск (новый объект АрхивМатчей) сохраняет второй матч БЕЗ затирания первого
    архив2 = match_archive.АрхивМатчей(tmp_path)
    st2 = goal4.СостояниеМатча()
    st2.матч_uid = "second_run_m01"
    st2.обработать(make_frame(s1=3, s2=2, clock_sec=90, phase=0x00, poss=2), 0.0)
    st2.обработать(make_frame(s1=3, s2=2, clock_sec=89, phase=0x00, poss=1), 0.5)
    rep2 = st2.отчёт("Ctrl+C", None, "живой матч")
    архив2.сохранить_матч(rep2, "ЦСКА", "Зенит", рендер_html=goal4.report_html)

    sess2 = json.loads((tmp_path / "matches" / "session.json").read_text(encoding="utf-8"))
    assert len(sess2) == 2
    assert sess2[0]["папка"] != sess2[1]["папка"]


def test_full_unabridged_log_and_no_autosave_flag(tmp_path, monkeypatch):
    st = goal4.СостояниеМатча()
    t = 0.0
    for i in range(460):
        # Пасы одной команды через свободный мяч + живой тик часов (без фриза часов)
        clk = max(1, 120 - int(t))
        st.обработать(make_frame(
            clock_sec=clk, phase=0x00, poss=0,
        ), t)
        t += 0.12
        clk = max(1, 120 - int(t))
        st.обработать(make_frame(
            clock_sec=clk, phase=0x00, poss=1,
            near1=(0 if i % 2 == 0 else 2), near2=1,
        ), t)
        t += 0.12

    rep = st.отчёт("полный лог", None, "тест")
    assert len(rep["смены_владения"]) > 400
    assert len(rep["ход_матча"]) > 400

    # Проверка --no-autosave через прогон_дельт
    sub_jsonl = tmp_path / "mini.jsonl"
    raw_lines = [
        json.dumps({"т": 0.0, "д": {hex(goal4.СЧЁТ_1): 0, hex(goal4.СЧЁТ_2): 0, hex(goal4.ФАЗА): 0x01, hex(goal4.ЧАСЫ_МИН): 2, hex(goal4.ЧАСЫ_СЕК_ДЕС): 0, hex(goal4.ЧАСЫ_СЕК_ЕД): 0}}),
        json.dumps({"т": 1.0, "д": {hex(goal4.ФАЗА): 0x00, hex(goal4.ЧАСЫ_МИН): 1, hex(goal4.ЧАСЫ_СЕК_ДЕС): 5, hex(goal4.ЧАСЫ_СЕК_ЕД): 9, hex(goal4.ФЛАГ_ВЛАДЕНИЯ_1): 0x80}}),
        json.dumps({"т": 2.5, "д": {hex(goal4.ЧАСЫ_СЕК_ЕД): 7, hex(goal4.СЧЁТ_1): 1}}),
    ]
    sub_jsonl.write_text("\n".join(raw_lines) + "\n", encoding="utf-8")

    exp_off = tmp_path / "exp_no_autosave"
    rc = goal4.главная([
        "--deltas", str(sub_jsonl), "--no-netplay", "--plain",
        "--export", str(exp_off), "--no-autosave",
    ])
    assert rc == 0
    assert (exp_off / "match_log.txt").is_file()
    assert not (exp_off / "matches").exists()


def test_deltas_autosave_rich_log_and_html_escaping(tmp_path):
    exp = tmp_path / "exp_10_0"
    rc = goal4.главная([
        "--deltas", str(ROOT / "export" / "ram_deltas_10-0.jsonl"),
        "--no-netplay", "--plain", "--export", str(exp),
    ])
    assert rc == 0
    assert (exp / "matches" / "session.json").is_file()
    assert (exp / "matches" / "index.html").is_file()

    sess = json.loads((exp / "matches" / "session.json").read_text(encoding="utf-8"))
    assert len(sess) == 1
    match_dir = exp / "matches" / sess[0]["папка"]
    assert (match_dir / "match_report.json").is_file()
    assert (match_dir / "match_report.html").is_file()
    assert (match_dir / "match_log.txt").is_file()

    log_txt = (match_dir / "match_log.txt").read_text(encoding="utf-8")
    assert "ПОЛНАЯ ХРОНОЛОГИЯ МАТЧА" in log_txt
    assert "нападающий" in log_txt
    assert "вратарь" in log_txt
    assert "10 : 0" in log_txt

    # Экранирование имён команд и ников в index.html и match_report.html
    архив = match_archive.АрхивМатчей(tmp_path / "xss")
    rep_xss = goal4.СостояниеМатча().отчёт("xss", None, "тест")
    архив.сохранить_матч(
        rep_xss, "<img src=x>", 'A"B',
        рендер_html=goal4.report_html,
    )
    idx_html = (tmp_path / "xss" / "matches" / "index.html").read_text(encoding="utf-8")
    m_html = (tmp_path / "xss" / "matches" / архив.записи[0]["папка"] / "match_report.html").read_text(encoding="utf-8")
    assert "<img src=x>" not in idx_html and "&lt;img src=x&gt;" in idx_html
    assert "<img src=x>" not in m_html and "&lt;img src=x&gt;" in m_html


def test_embedded_pads_and_teams_fallback_and_override(tmp_path, monkeypatch):
    old_pads = {1: list(goal4.ПАДЫ[1]), 2: list(goal4.ПАДЫ[2])}
    old_teams = dict(goal4.ИМЕНА_КОМАНД)
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    res_dir = tmp_path / "meipass_bundle"
    res_dir.mkdir()
    (res_dir / "teams.json").write_text('{"2": "Встроенная Италия", "9": "Встроенный Тайланд"}', encoding="utf-8")
    (res_dir / "pads.json").write_text('{"команда_1": [1, 7, 3, 5, 9, 11], "команда_2": [2, 4, 6, 8, 12, 10]}', encoding="utf-8")

    monkeypatch.setattr(goal4, "КОРЕНЬ", empty_dir)
    monkeypatch.setattr(goal4, "РЕСУРСЫ", res_dir)
    monkeypatch.chdir(empty_dir)
    try:
        # 1. Внешних файлов нет -> берётся встроенный бандл из РЕСУРСЫ (_MEIPASS)
        goal4.ИМЕНА_КОМАНД.clear()
        goal4.загрузить_имена()
        goal4.загрузить_пады()
        assert goal4.имя_команды(2) == "Встроенная Италия"
        assert goal4.ПАДЫ[1] == [1, 7, 3, 5, 9, 11]
        assert goal4.ПАДЫ[2] == [2, 4, 6, 8, 12, 10]

        # 2. Если даже РЕСУРСЫ пуст -> работают вшитые константы по умолчанию
        empty_res = tmp_path / "no_res"
        empty_res.mkdir()
        monkeypatch.setattr(goal4, "РЕСУРСЫ", empty_res)
        goal4.ИМЕНА_КОМАНД.clear()
        goal4.ПАДЫ[1] = [99] * 6
        goal4.загрузить_имена()
        goal4.загрузить_пады()
        assert goal4.имя_команды(2) == "Италия"
        assert goal4.имя_команды(9) == "Тайланд"
        assert goal4.ПАДЫ[1] == [1, 7, 3, 5, 9, 11]
        assert goal4.ПАДЫ[2] == [2, 4, 6, 8, 12, 10]

        # 3. Внешний файл рядом с EXE (КОРЕНЬ) имеет приоритет над встроенным
        (empty_dir / "teams.json").write_text('{"2": "Кастомная Команда"}', encoding="utf-8")
        (empty_dir / "pads.json").write_text('{"команда_1": [11, 9, 7, 5, 3, 1], "команда_2": [12, 10, 8, 6, 4, 2]}', encoding="utf-8")
        monkeypatch.setattr(goal4, "РЕСУРСЫ", res_dir)
        goal4.загрузить_имена()
        goal4.загрузить_пады()
        assert goal4.имя_команды(2) == "Кастомная Команда"
        assert goal4.ПАДЫ[1] == [11, 9, 7, 5, 3, 1]
        assert goal4.ПАДЫ[2] == [12, 10, 8, 6, 4, 2]
    finally:
        goal4.ПАДЫ[1] = old_pads[1]
        goal4.ПАДЫ[2] = old_pads[2]
        goal4.ИМЕНА_КОМАНД.clear()
        goal4.ИМЕНА_КОМАНД.update(old_teams)
