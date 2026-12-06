"""One-screen, two-team console scoreboard and roster."""


def _number(value):
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def _pair(values, fallback=(0, 0)):
    values = values if isinstance(values, (list, tuple)) else fallback
    values = list(values[:2]) + [0, 0]
    return _number(values[0]), _number(values[1])


def lines(live, battle, width=100, height=40):
    """Render both lineups and match/series scores without console scrolling."""
    width, height = max(20, width), max(8, height)
    col_width = max(8, (width - 3) // 2)
    totals = battle.get("totals", {})
    score = live.get("счёт", {})
    names = (live.get("команды") or {}).get("имена") or ["Команда 1", "Команда 2"]
    names = (list(names) + ["Команда 2"])[:2]
    number = _number

    def pair(key):
        return _pair(totals.get(key))

    def split(left, right):
        return f"{left[:col_width]:<{col_width}} │ {right[:col_width]:<{col_width}}"

    rows = [
        f"Goal 4 Tracker  ·  {battle.get('title', 'Минибатл')}  ·  {battle.get('status', '')}".rstrip(' ·'),
        f"Серия  Победы {pair('wins')[0]}:{pair('wins')[1]}  ·  Голы {pair('goals')[0]}:{pair('goals')[1]}  ·  матчей {totals.get('completed', 0)}",
        f"Серия: пасы {pair('passes')[0]}:{pair('passes')[1]}  ·  удары {pair('shots')[0]}:{pair('shots')[1]}  ·  сейвы {pair('saves')[0]}:{pair('saves')[1]}",
        "─" * width,
        split(f"{names[0]}  {score.get('команда_1', 0)}",
              f"{score.get('команда_2', 0)}  {names[1]}"),
        f"Матч #{live.get('матч_номер', 1)}  ·  {live.get('тайм', 1)} тайм  ·  {live.get('фаза', {}).get('имя', 'Ожидание')}  ·  {live.get('т_матча', 0):.0f} с  ·  фолы {((live.get('события') or {}).get('фолы', 0))}",
        split("КОМАНДА 1", "КОМАНДА 2"),
        split("Владение    —", "Владение    —"),
        split("Удары/створ   0/0", "Удары/створ   0/0"),
        split("Пасы          0", "Пасы          0"),
        split(f"Отборы     {((live.get('события') or {}).get('отборы') or {}).get('1', 0):>3} / {((live.get('события') or {}).get('отборы') or {}).get('2', 0):<3}",
              f"Сейвы      {((live.get('события') or {}).get('сейвы') or {}).get('2', 0):>3} / {((live.get('события') or {}).get('сейвы') or {}).get('1', 0):<3}"),
        split("Сейвы          0", "Сейвы          0"),
    ]

    events = live.get("события") or {}
    shots = events.get("удары_в_створ") or {}
    possession = live.get("владение") or {}
    rows[7] = split(
        f"Владение   {possession.get('команда_1', 0)}%",
        f"Владение   {possession.get('команда_2', 0)}%")
    rows[8] = split(
        f"Удары/створ {events.get('удары', {}).get('1', 0):>2}/{shots.get('1', 0):<2}",
        f"Удары/створ {events.get('удары', {}).get('2', 0):>2}/{shots.get('2', 0):<2}")
    rows[9] = split(
        f"Пасы        {events.get('пасы', {}).get('1', 0):>3}",
        f"Пасы        {events.get('пасы', {}).get('2', 0):>3}")
    rows[10] = split(
        f"Отборы      {events.get('отборы', {}).get('1', 0):>3}  ·  перехв. {events.get('перехваты', {}).get('1', 0):>3}",
        f"Отборы      {events.get('отборы', {}).get('2', 0):>3}  ·  перехв. {events.get('перехваты', {}).get('2', 0):>3}")
    rows[11] = split(
        f"Сейвы       {events.get('сейвы', {}).get('1', 0):>3}",
        f"Сейвы       {events.get('сейвы', {}).get('2', 0):>3}")

    weather, ball = live.get("погода", {}), live.get("мяч", {})
    surface = live.get("поверхность", {})
    rows += [
        f"СРЕДА  Поле {live.get('поле', {}).get('название', '—')} · {surface.get('состояние', '—')} {surface.get('влажность_процент', 0)}%  |  Погода {weather.get('погода', '—')} · ветер {weather.get('ветер_направление') or 'штиль'} {weather.get('сила_ветра', 0)}",
        f"Мяч {ball.get('состояние', '—')}  ·  суперы {number(ball.get('суперов', 0))} матч / {number((battle.get('environment') or {}).get('super_detections', 0))} серия  ·  молнии {events.get('молний', 0)}  ·  смерчи {events.get('смерчей', 0)}",
    ]
    if battle.get("recovery_pending"):
        rows.append("! Прерванный матч: продолжение доступно в браузере")
    rows += [split("СОСТАВ 1 · PAD / ИГРОК / Г-П-О", "СОСТАВ 2 · PAD / ИГРОК / Г-П-О")]

    participants = battle.get("participants") or {}
    players = live.get("игроки") or []

    def player_row(team, slot):
        team_players = sorted((p for p in players if p.get("команда") == team),
                              key=lambda p: p.get("слот", 99))
        if slot >= len(team_players):
            return "—"
        player = team_players[slot]
        pad = player.get("физический_пад", player.get("пад"))
        participant = participants.get(str(pad), {}) if pad is not None else {}
        person = participant.get("name") or player.get("позиция") or "Игрок"
        jersey = player.get("номер_состава")
        if jersey:
            person = f"{person} №{jersey}"
        prefix = f"P{pad:02}" if isinstance(pad, int) else "P—"
        keeper = "ВР" if player.get("вратарь") else ""
        person_width = max(1, col_width - 13)
        return (f"{prefix:>3} {person[:person_width]:<{person_width}} "
                f"{player.get('голы', 0):>2} {player.get('пасы', 0):>2} "
                f"{player.get('отборы', 0):>2}{keeper:>2}")[:col_width]

    for i in range(6):
        rows.append(split(player_row(1, i), player_row(2, i)))

    footer = "Перерыв / состав / архив — в браузере  ·  Ctrl+C — сохранить и выйти"
    rows.append(footer)
    return [row[:width] for row in rows[:height]]
