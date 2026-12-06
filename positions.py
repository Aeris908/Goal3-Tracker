#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Точные realtime-позиции и старые оценочные записи (Goal 3 NST [T358]).

Координаты всех 12 игроков и мяча найдены в mapper WRAM: раздельные
массивы XYZ, signed 16.8, смещения $1880–$198C. Индексы 0–11 — игроки,
12 — мяч. `точные_позиции` декодирует два блока по 8192 байта без камеры,
сглаживания или округления; `точная_карта_html` показывает JSON основного
трекера. Границы условной разметки карты отдельно не подтверждены по ROM.

Совместимость со старыми записями
-------------------------------
`КартаПозиций`, `html` и CLI ниже сохраняют ОЦЕНОЧНЫЙ алгоритм для старых
дельт CPU RAM без WRAM: камера $00EC–$00EF оценивает мяч, $0674/$0675 и
$0676/$0677 — ближайших игроков и дистанции. Среднее за 20 секунд — не
фактические координаты игроков. Массивы оригинала $0314/$0327/$034D/$0360
и значения $0668–$0673 не следует путать с найденными массивами WRAM.

  python positions.py --deltas export/ram_deltas_10-0.jsonl
        -> export/positions.html (старый оценочный реплей с ползунком)
  python positions.py --live
        -> export/positions_live.html (старый оценочный live-режим)

Точная realtime-карта доступна в основном трекере, а не в этом CLI.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import deque
from pathlib import Path

from material_ui import material_style

КОРЕНЬ = Path(__file__).resolve().parent
EXPORT = КОРЕНЬ / "export"

# проверенные адреса
КАМЕРА_X_LO, КАМЕРА_X_HI = 0x00EC, 0x00ED
КАМЕРА_Y_LO, КАМЕРА_Y_HI = 0x00EE, 0x00EF
БЛИЖ_1, БЛИЖ_2 = 0x0674, 0x0675
ДИСТ_1, ДИСТ_2 = 0x0676, 0x0677
ФЛАГ_1, ФЛАГ_2 = 0x052A, 0x052B
СЧЁТ_1, СЧЁТ_2 = 0x052E, 0x052F
КОМАНДА_1, КОМАНДА_2 = 0x052C, 0x052D
ФАЗА = 0x005C

ШИРИНА_ПОЛЯ = 704.0
ВЫСОТА_ПОЛЯ = 256.0
СЛОТОВ = 6
ОКНО_СЕК = 20.0          # скользящее окно «текущей» оценки позиции
АЛЬФА_СРЕДНЕГО = 0.02    # долгосрочная расстановка

# Калибровка «камера -> доля поля» по 5 парам скриншот+ОЗУ из export/calib/.
# Бралась белая рамка миникарты (x 185..564, y 518..691) и центр маркера
# мяча; получились доли X 0.192 / 0.547 / 0.809 при камере 64 / 400 / 682
# и доли Y 0.276 / 0.588 / 0.921 при камере 0 / 72 / 175. Умножаем на
# размер нашего поля. Камера ходит нелинейно, поэтому интерполируем.
КАЛИБР_X = [(64.0, 0.192 * 704), (400.0, 0.547 * 704), (682.0, 0.809 * 704)]
КАЛИБР_Y = [(0.0, 0.276 * 256), (72.0, 0.588 * 256), (175.0, 0.921 * 256)]
АЛЬФА_МЯЧА = 0.6         # лёгкое сглаживание дрожи камеры
ФАЗ_ГИСТЕРЕЗИС = 3       # столько кадров подряд должна идти игра


def точные_позиции(wram: bytes, память: bytes) -> dict:
    """Декодировать XYZ (signed 16.8) объектов 0–12 из mapper WRAM.

    CPU RAM используется только для фазы. Нулевой снимок означает ожидание
    матча, но совпадения позиций и любая ненулевая компонента допустимы.
    """
    if len(wram) != 8192 or len(память) != 8192:
        return {"доступна": False, "ошибка": "Нужны блоки WRAM и RAM по 8192 байта",
                "игроки": [], "мяч": None}

    координаты = []
    for объект in range(13):
        точка = {}
        for ось, sub, lo, hi in (("x", 0x1880, 0x18A0, 0x18C0),
                                 ("y", 0x18E0, 0x1900, 0x1920),
                                 ("z", 0x1940, 0x1960, 0x1980)):
            число = (wram[sub + объект] | (wram[lo + объект] << 8)
                     | (wram[hi + объект] << 16))
            if число & 0x800000:
                число -= 0x1000000
            точка[ось] = число / 256.0
        координаты.append(точка)

    if not any(значение for точка in координаты for значение in точка.values()):
        return {"доступна": False, "источник": "WRAM", "фаза": память[ФАЗА],
                "ошибка": "Ожидание матча: координаты WRAM пока нулевые",
                "игроки": [], "мяч": None}
    return {
        "доступна": True, "источник": "WRAM", "фаза": память[ФАЗА],
        "игроки": [{"объект": i, "команда": i % 2 + 1, "слот": i // 2, **точка}
                   for i, точка in enumerate(координаты[:12])],
        "мяч": координаты[12],
    }


def в_поле(камера: float, точки: list[tuple[float, float]]) -> float:
    """Перевести значение камеры в координату поля по трём точкам."""
    if камера <= точки[0][0]:
        return точки[0][1]
    for (x0, y0), (x1, y1) in zip(точки, точки[1:]):
        if камера <= x1:
            return y0 + (камера - x0) * (y1 - y0) / (x1 - x0)
    return точки[-1][1]


def загрузить_имена() -> dict[int, str]:
    for путь in (КОРЕНЬ / "teams.json", Path.cwd() / "teams.json"):
        if not путь.is_file():
            continue
        try:
            данные = json.loads(путь.read_text(encoding="utf-8"))
            return {int(к): str(в) for к, в in данные.items()
                    if not str(к).startswith("_") and str(в) not in ("", "—")}
        except Exception:
            pass
    return {}


def загрузить_пады() -> dict[int, list[int]]:
    for путь in (КОРЕНЬ / "pads.json", Path.cwd() / "pads.json"):
        if not путь.is_file():
            continue
        try:
            данные = json.loads(путь.read_text(encoding="utf-8"))
            return {т: list(данные[f"команда_{т}"]) for т in (1, 2)}
        except Exception:
            pass
    return {1: list(range(1, 12, 2)), 2: list(range(2, 13, 2))}


class КартаПозиций:
    """Накопитель оценок позиций: по близости к мячу."""

    def __init__(self, имена: dict[int, str] | None = None,
                 пады: dict[int, list[int]] | None = None) -> None:
        self.имена = имена if имена is not None else загрузить_имена()
        self.пады = пады if пады is not None else загрузить_пады()
        self.история: dict[tuple[int, int], deque] = {}
        self.среднее: dict[tuple[int, int], tuple[float, float]] = {}
        self.команды: tuple[int, int] = (0, 0)
        self.фазы: deque = deque(maxlen=ФАЗ_ГИСТЕРЕЗИС)
        self.в_игре = False
        self.мяч: list[float] = [ШИРИНА_ПОЛЯ / 2, ВЫСОТА_ПОЛЯ / 2]
        self.мяч_сырой: float | None = None
        self.время_кика = -999.0

    def _пад(self, команда: int, слот: int) -> int:
        список = self.пады.get(команда) or []
        return список[слот] if слот < len(список) else 2 * слот + команда

    def обработать(self, память: bytes, t: float) -> None:
        self.команды = (память[КОМАНДА_1] & 0x0F, память[КОМАНДА_2] & 0x0F)
        self.фазы.append(память[ФАЗА])
        # Камера возвращается к центру на разводке/голе/паузе. Если рисовать
        # эти кадры, мяч «телепортируется». Требуем несколько игровых кадров
        # подряд и на остальных замораживаем мяч на последней позиции.
        было_не_игрой = not self.в_игре
        self.в_игре = (len(self.фазы) == ФАЗ_ГИСТЕРЕЗИС
                       and all(ф == 0x00 for ф in self.фазы))
        if not self.в_игре:
            return
        камера_x = float(память[КАМЕРА_X_LO] + 256 * память[КАМЕРА_X_HI])
        камера_y = float(память[КАМЕРА_Y_LO] + 256 * память[КАМЕРА_Y_HI])
        мяч_x = в_поле(камера_x, КАЛИБР_X)
        мяч_y = в_поле(камера_y, КАЛИБР_Y)
        if self.мяч_сырой is None or было_не_игрой:
            # после разводки мяч физически в центре: ставим сразу, без
            # растянутого «догоняющего» движения
            if было_не_игрой:
                self.время_кика = t
            self.мяч = [мяч_x, мяч_y]
        else:
            self.мяч[0] += АЛЬФА_МЯЧА * (мяч_x - self.мяч[0])
            self.мяч[1] += АЛЬФА_МЯЧА * (мяч_y - self.мяч[1])
        self.мяч_сырой = камера_x
        for команда, адрес in ((1, БЛИЖ_1), (2, БЛИЖ_2)):
            сырой = память[адрес]
            if сырой == 0xFF:
                continue
            слот = сырой // 2
            if not 0 <= слот < СЛОТОВ:
                continue
            ключ = (команда, слот)
            if ключ not in self.история:
                self.история[ключ] = deque(maxlen=600)
            self.история[ключ].append((t, мяч_x, мяч_y))
            if ключ in self.среднее:
                x, y = self.среднее[ключ]
                self.среднее[ключ] = (
                    x + АЛЬФА_СРЕДНЕГО * (мяч_x - x),
                    y + АЛЬФА_СРЕДНЕГО * (мяч_y - y))
            else:
                self.среднее[ключ] = (мяч_x, мяч_y)

    def _оценка(self, команда: int, слот: int, t: float) -> dict:
        ключ = (команда, слот)
        история = self.история.get(ключ)
        свежие = [(x, y) for м, x, y in (история or ())
                  if t - м <= ОКНО_СЕК]
        if свежие:
            x = sum(п[0] for п in свежие) / len(свежие)
            y = sum(п[1] for п in свежие) / len(свежие)
            возраст = t - история[-1][0] if история else 999.0
            уверенность = max(0.3, min(1.0, len(свежие) / 30))
        elif ключ in self.среднее:
            x, y = self.среднее[ключ]
            возраст = t - история[-1][0] if история else 999.0
            уверенность = 0.25
        else:
            # данных ещё нет — ставим в условную «полосу» слота
            x = 100.0 + слот * 90.0 if команда == 1 else 600.0 - слот * 90.0
            y = 28.0 + слот * 40.0
            возраст, уверенность = 999.0, 0.15
        return {
            "kom": команда, "slot": слот, "pad": self._пад(команда, слот),
            "x": round(min(max(x, 8), ШИРИНА_ПОЛЯ - 8), 1),
            "y": round(min(max(y, 8), ВЫСОТА_ПОЛЯ - 8), 1),
            "age": round(возраст, 1),
            "u": round(уверенность, 2),
        }

    def снимок(self, память: bytes, t: float) -> dict:
        мяч_x, мяч_y = self.мяч
        ближайшие = []
        for команда, адрес_ближ, адрес_дист in ((1, БЛИЖ_1, ДИСТ_1),
                                                (2, БЛИЖ_2, ДИСТ_2)):
            сырой = память[адрес_ближ]
            if сырой == 0xFF:
                continue
            ближайшие.append({
                "kom": команда,
                "slot": сырой // 2,
                "pad": self._пад(команда, сырой // 2),
                "dist": память[адрес_дист],
            })

        def счёт(байт: int) -> int:
            return (байт >> 4) * 10 + (байт & 0x0F)   # BCD

        return {
            "t": round(t, 1),
            "play": 1 if self.в_игре else 0,
            "kick": 1 if t - self.время_кика < 1.0 else 0,
            "m": [round(min(max(мяч_x, 8), ШИРИНА_ПОЛЯ - 8), 1),
                  round(min(max(мяч_y, 8), ВЫСОТА_ПОЛЯ - 8), 1)],
            "s": [счёт(память[СЧЁТ_1]), счёт(память[СЧЁТ_2])],
            "c": [self.имена.get(self.команды[0], f"ID {self.команды[0]}"),
                  self.имена.get(self.команды[1], f"ID {self.команды[1]}")],
            "v": (1 if память[ФЛАГ_1] & 0x80 else
                  2 if память[ФЛАГ_2] & 0x80 else 0),
            "p": [self._оценка(к, с, t)
                  for к in (1, 2) for с in range(СЛОТОВ)],
            "b": ближайшие,
        }


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

def точная_карта_html() -> str:
    """Самодостаточная iframe-страница; состояние публикует основной трекер."""
    return r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Goal 4 Tracker — точные позиции</title>
<style>
:root{color-scheme:dark;--bg:#0e1620;--panel:#16212d;--line:#26384a;
  --fg:#e9f1f8;--dim:#a5bacb;--blue:#4aa8ff;--red:#ff6b6b;
  --ok:#37d67a;--warn:#ffb454}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;padding:16px;background:var(--bg);color:var(--fg);
  font-family:"Segoe UI",system-ui,sans-serif;font-size:14px}
main{max-width:1080px;margin:auto;min-width:0}
header{display:flex;align-items:center;justify-content:space-between;gap:12px;
  border-bottom:1px solid var(--line);padding-bottom:12px}
.brand{color:var(--dim);font-size:11px;letter-spacing:.16em;text-transform:uppercase}
h1{font-family:"Arial Narrow","Segoe UI",sans-serif;font-size:23px;margin:4px 0 0}
.count{text-align:right;white-space:nowrap;font-family:Consolas,monospace}
.count strong{font-size:26px;display:block;line-height:1.1}
.count span{font-size:11px;color:var(--dim)}
.telemetry{display:flex;gap:8px 18px;align-items:center;flex-wrap:wrap;
  margin:12px 0;font-size:12px;font-variant-numeric:tabular-nums}
#status{color:var(--warn);flex:1 1 210px;overflow-wrap:anywhere}
#status[data-kind="live"]{color:var(--ok)}
.source{font-family:Consolas,monospace;color:var(--dim)}
.teams{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:12px}
.team{border-left:3px solid var(--blue);padding:8px 12px;background:var(--panel);min-width:0}
.team.red{border-color:var(--red)}
.team strong{display:block;overflow-wrap:anywhere;font-size:14px}
.team small{display:block;color:var(--dim);margin-top:3px}
.stage{position:relative;border:1px solid var(--line);border-radius:8px;overflow:hidden;
  background:#101f24}
svg{display:block;width:100%;height:auto;min-height:170px}
.pitch-lines{stroke:#77968e;stroke-width:1.5;fill:none;stroke-dasharray:6 5}
.grid-label{font:11px Consolas,monospace;fill:#a5bacb}
.object{cursor:pointer;outline:none}
.marker{stroke:var(--fg);stroke-width:1.8;fill:var(--blue)}
.object.red .marker{fill:var(--red)}
.object.ball .marker{fill:var(--fg);stroke:#101820;stroke-width:2.5}
.object-label{font:600 12px "Segoe UI",sans-serif;text-anchor:middle;fill:var(--fg);
  paint-order:stroke;stroke:#101820;stroke-width:3;stroke-linejoin:round;pointer-events:none}
.halo{fill:none;stroke:var(--warn);stroke-width:2;opacity:0;pointer-events:none}
.object.selected .halo,.object:focus-visible .halo{opacity:1}
#empty{position:absolute;inset:0;display:grid;place-content:center;text-align:center;
  padding:24px;color:var(--fg);background:#0e1620d9;overflow-wrap:anywhere}
.axis-note{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;
  color:var(--dim);font:11px Consolas,monospace;margin:8px 0 12px}
.details{border:1px solid var(--line);background:var(--panel);padding:12px;border-radius:8px;
  min-height:88px;overflow-wrap:anywhere}
#detail-name{font-weight:600;margin:0 0 8px}
#detail-xyz{display:flex;gap:6px 22px;flex-wrap:wrap;font:13px Consolas,monospace}
#detail-extra{margin-top:8px;color:var(--dim);font-size:12px}
.roster{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;margin:12px 0}
.player-button{min-width:0;min-height:44px;text-align:left;padding:7px 10px;
  border:1px solid var(--line);border-left:3px solid var(--blue);border-radius:4px;
  background:var(--panel);color:var(--fg);font:inherit;cursor:pointer}
.player-button.red{border-left-color:var(--red)}
.player-button.ball{border-left-color:var(--fg)}
.player-button span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.player-button small{display:block;color:var(--dim);overflow:hidden;text-overflow:ellipsis;
  white-space:nowrap;font-size:11px;margin-top:2px}
.player-button:hover,.player-button.selected{background:#233446}
.player-button:focus-visible{outline:2px solid var(--warn);outline-offset:2px}
.legend{display:flex;gap:10px 20px;flex-wrap:wrap;font-size:12px;color:var(--dim)}
.swatch{display:inline-block;width:9px;height:9px;background:var(--blue);border-radius:50%;
  margin-right:6px}
.swatch.red{background:var(--red);border-radius:0;transform:rotate(45deg)}
.swatch.ball{background:var(--fg)}
.note{font-size:12px;line-height:1.6;color:var(--dim);margin:10px 0 0}
@media(max-width:600px){body{padding:10px}h1{font-size:20px}.roster{grid-template-columns:repeat(2,minmax(0,1fr))}
  .team{padding:8px}.telemetry{gap:6px 12px}.brand{font-size:10px}.count strong{font-size:23px}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;
  transition:none!important;scroll-behavior:auto!important}}
</style>
__MATERIAL_STYLE__
</head>
<body class="material-page map-page">
<main>
<header><div><div class="brand">Goal 4 Tracker / координаты объектов</div>
<h1>Позиции на поле</h1></div>
<div class="count"><strong id="count">0/12</strong><span>игроков · + мяч</span></div></header>
<div class="telemetry"><span id="status" role="status" aria-live="polite">Ожидание данных…</span>
<span class="source">Источник: WRAM</span><span id="clock">Время —</span><span id="phase">Фаза —</span></div>
<div class="teams">
<div class="team"><strong id="team-1">Команда 1</strong><small id="side-1">Сторона: —</small></div>
<div class="team red"><strong id="team-2">Команда 2</strong><small id="side-2">Сторона: —</small></div>
</div>
<div class="stage">
<svg id="field" viewBox="64 0 896 400" role="group" aria-labelledby="field-title field-description">
<title id="field-title">Точная карта 12 игроков и мяча, вид сверху</title>
<desc id="field-description">Физические координаты X вправо, Y вниз. Высота Z не смещает точку.
Выберите объект клавишей Tab или в списке под полем. Совпадающие точки не разнесены искусственно.</desc>
<defs><pattern id="grid" width="64" height="48" patternUnits="userSpaceOnUse">
<path d="M 64 0 L 0 0 0 48" fill="none" stroke="#263e43" stroke-width=".6"/></pattern></defs>
<rect x="64" y="0" width="896" height="400" fill="url(#grid)"/>
<rect x="128" y="48" width="768" height="288" fill="#183c32" fill-opacity=".65"/>
<g class="pitch-lines">
<rect x="128" y="48" width="768" height="288"/>
<path d="M512 48V336 M104 160H128V224H104Z M896 160H920V224H896"/>
<circle cx="512" cy="192" r="48"/>
<rect x="128" y="112" width="112" height="160"/>
<rect x="784" y="112" width="112" height="160"/>
</g>
<g class="grid-label"><text x="128" y="29">X 128</text><text x="850" y="29">X 896</text>
<text x="73" y="52">Y 48</text><text x="69" y="340">Y 336</text></g>
<g id="objects" visibility="hidden"></g>
</svg>
<div id="empty">Ожидание данных матча</div>
</div>
<div class="axis-note"><span>X → · Y ↓ · Z — высота, отдельно</span><span>Без камеры и сглаживания</span></div>
<section class="details" aria-label="Данные выбранного объекта">
<p id="detail-name">Выберите игрока или мяч</p>
<div id="detail-xyz"><span id="detail-x">X —</span><span id="detail-y">Y —</span><span id="detail-z">Z —</span></div>
<div id="detail-extra">Наведение, фокус или нажатие — точные XYZ и ник.</div>
</section>
<div id="roster" class="roster" role="group" aria-label="Все 12 игроков и мяч" hidden></div>
<div class="legend" aria-label="Легенда">
<span><i class="swatch" aria-hidden="true"></i>Круг — команда 1</span>
<span><i class="swatch red" aria-hidden="true"></i>Ромб — команда 2</span>
<span><i class="swatch ball" aria-hidden="true"></i>Белый — мяч</span>
</div>
<p class="note">Над точкой показаны ник или физический пад; статус управления отмечен как человек, бот либо неизвестно. PAD, слот и индекс объекта —
в деталях и списке под полем. Совпадающие позиции сохранены; каждого игрока можно выбрать в списке.</p>
<p class="note">Разметка условная: X 128–896, Y 48–336. Границы не подтверждены по ROM.
Координаты не ограничиваются разметкой; масштаб расширяется для объектов за её пределами.</p>
<noscript><p>Для realtime-карты включите JavaScript.</p></noscript>
</main>
<script>
(() => {
'use strict';
const NS = 'http://www.w3.org/2000/svg';
if(new URLSearchParams(location.search).get('compact') === '1') {
  document.body.classList.add('compact-map');
  const style = document.createElement('style');
  style.textContent = `html,body.compact-map{background:transparent;margin:0;padding:0;height:100%;overflow:hidden}
    .compact-map main{max-width:none;height:100%;padding:0;display:flex;flex-direction:column}
    .compact-map main>header,.compact-map .teams,.compact-map .axis-note,.compact-map .details,
    .compact-map .roster,.compact-map .legend,.compact-map .note{display:none!important}
    .compact-map .telemetry{margin:0;padding:2px 10px;font-size:10px;flex:none}
    .compact-map .telemetry>:not(#status){display:none}
    .compact-map .stage{flex:1;min-height:0;border:0;border-radius:0;background:transparent}
    .compact-map svg{height:100%;min-height:0;width:100%}.compact-map .grid-label{display:none}
    .compact-map .object-label{display:none}.compact-map #empty{font-size:12px}
    .compact-map #status[data-kind=live]{font-size:0}
    .compact-map #status[data-kind=live]:after{content:'Карта обновляется';font-size:10px}`;
  document.head.append(style);
}
const POLL_MS = 33, STALE_MS = 2000;
const byId = id => document.getElementById(id);
const svg = byId('field'), layer = byId('objects'), roster = byId('roster');
let current = null, selected = 12, lastUpdated = 0, busy = false;
const entries = new Map();
function text(node, value) {
  const next = String(value);
  if (node.textContent !== next) node.textContent = next;
}
function el(tag, attrs = {}) {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}
function nickname(p) { return typeof p['ник'] === 'string' ? p['ник'] : ''; }
function label(p) {
  if (nickname(p)) return nickname(p);
  if (p['контроллер'] === 'человек' && Number.isInteger(p['пад'])) return `PAD ${p['пад']}`;
  if (p['контроллер'] === 'бот') return 'бот';
  return 'управление неизвестно';
}
function padLabel(p) {
  return Number.isInteger(p['пад']) ? `PAD ${p['пад']}` : `объект ${p['объект'] + 1}`;
}
function teamName(frame, team) {
  const name = frame['команды']?.[team - 1];
  return typeof name === 'string' && name ? name : `Команда ${team}`;
}
function description(p, ball, frame) {
  const name = ball ? 'Мяч' : `${label(p)} · ${padLabel(p)} · ${teamName(frame, p['команда'])}`;
  return `${name} · X ${p.x} · Y ${p.y} · Z ${p.z}`;
}
function details() {
  if (!current) return;
  const ball = selected === 12;
  const p = ball ? current['мяч'] : current['игроки'].find(p => p['объект'] === selected);
  text(byId('detail-name'), ball ? 'Мяч' : label(p));
  for (const axis of ['x', 'y', 'z']) text(byId(`detail-${axis}`), `${axis.toUpperCase()} ${p[axis]}`);
  text(byId('detail-extra'), ball ? 'Объект 12 · Z — высота над полем' :
    `${padLabel(p)} · ${teamName(current, p['команда'])} · слот ${p['слот']} · индекс объекта ${p['объект']}`);
  for (const [id, entry] of entries) {
    entry.marker.classList.toggle('selected', id === selected);
    entry.button.classList.toggle('selected', id === selected);
    entry.button.setAttribute('aria-pressed', String(id === selected));
  }
}
function select(id) { if (current) { selected = id; details(); } }
function makeEntry(id, team) {
  const ball = id === 12, style = ball ? ' ball' : team === 2 ? ' red' : '';
  const marker = el('g', {id: `object-${id}`, class: 'object' + style,
    'data-object': id, tabindex: 0, role: 'button', 'aria-describedby': 'detail-extra'});
  const title = el('title');
  marker.append(title, el('circle', {r: 17, class: 'halo'}));
  marker.append(ball || team === 1 ? el('circle', {r: ball ? 7 : 10, class: 'marker'}) :
    el('path', {d: 'M0 -12L12 0L0 12L-12 0Z', class: 'marker'}));
  const caption = el('text', {y: -19, class: 'object-label'});
  marker.append(caption);
  const button = document.createElement('button');
  button.type = 'button'; button.id = `select-object-${id}`; button.className = 'player-button' + style;
  const name = document.createElement('span'), nick = document.createElement('small');
  button.append(name, nick);
  for (const node of [marker, button]) {
    node.addEventListener('mouseenter', () => select(id));
    node.addEventListener('focus', () => select(id));
    node.addEventListener('click', () => select(id));
  }
  marker.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select(id); }
  });
  layer.append(marker); roster.append(button);
  const entry = {marker, title, caption, button, name, nick};
  entries.set(id, entry);
  return entry;
}
function unavailable(message, kind = 'waiting') {
  current = null;
  layer.setAttribute('visibility', 'hidden');
  layer.setAttribute('aria-hidden', 'true');
  roster.hidden = true;
  byId('empty').hidden = false;
  text(byId('empty'), message);
  text(byId('status'), message);
  byId('status').dataset.kind = kind;
  text(byId('count'), '0/12');
  text(byId('clock'), 'Время —'); text(byId('phase'), 'Фаза —');
  text(byId('detail-name'), 'Позиции недоступны');
  for (const axis of ['x', 'y', 'z']) text(byId(`detail-${axis}`), `${axis.toUpperCase()} —`);
  text(byId('detail-extra'), 'Появятся автоматически после получения свежего состояния.');
}
function validPoint(p) {
  return p && ['x', 'y', 'z'].every(axis => Number.isFinite(p[axis]));
}
function обновитьКарту(frame) {
  if (!frame || !Number.isFinite(frame['обновлено'])) {
    unavailable('Нет корректной метки времени состояния'); return;
  }
  lastUpdated = frame['обновлено'] * 1000;
  if (Date.now() - lastUpdated > STALE_MS) {
    unavailable('Данные устарели: нет обновления более 2 с', 'stale'); return;
  }
  if (frame['доступна'] !== true) {
    unavailable(typeof frame['ошибка'] === 'string' ? frame['ошибка'] : 'Ожидание матча'); return;
  }
  const players = frame['игроки'];
  if (frame['источник'] !== 'WRAM' || !Array.isArray(players) || players.length !== 12 ||
      !players.every(p => validPoint(p) && Number.isInteger(p['объект']) &&
        p['объект'] >= 0 && p['объект'] < 12 && p['команда'] === p['объект'] % 2 + 1 &&
        p['слот'] === Math.floor(p['объект'] / 2)) ||
      new Set(players.map(p => p['объект'])).size !== 12 || !validPoint(frame['мяч'])) {
    unavailable('Некорректный снимок: нужны 12 игроков и мяч из WRAM'); return;
  }
  current = frame;
  let left = 64, top = 0, right = 960, bottom = 400;
  for (const p of [...players, frame['мяч']]) {
    const ball = p === frame['мяч'], id = ball ? 12 : p['объект'];
    const entry = entries.get(id) || makeEntry(id, p['команда']);
    // Полевые X/Y передаются напрямую: Z — только высота в деталях.
    entry.marker.setAttribute('transform', `translate(${p.x} ${p.y})`);
    entry.marker.dataset.x = String(p.x); entry.marker.dataset.y = String(p.y);
    entry.marker.dataset.z = String(p.z);
    const summary = description(p, ball, frame);
    text(entry.title, summary); entry.marker.setAttribute('aria-label', summary);
    entry.button.setAttribute('aria-label', summary);
    text(entry.caption, ball ? 'мяч' : label(p));
    text(entry.name, ball ? 'Мяч' : label(p));
    text(entry.nick, ball ? 'XYZ · высота отдельно' : `${padLabel(p)} · Команда ${p['команда']}`);
    left = Math.min(left, p.x - 40); right = Math.max(right, p.x + 40);
    top = Math.min(top, p.y - 40); bottom = Math.max(bottom, p.y + 40);
  }
  svg.setAttribute('viewBox', `${left} ${top} ${right - left} ${bottom - top}`);
  for (const team of [1, 2]) {
    text(byId(`team-${team}`), teamName(frame, team));
    const side = frame['стороны']?.[String(team)];
    text(byId(`side-${team}`), `Сторона: ${side === 'право' ? 'справа' : side === 'лево' ? 'слева' : '—'}`);
  }
  text(byId('count'), '12/12');
  text(byId('clock'), Number.isFinite(frame['т']) ? `Время ${frame['т'].toFixed(1)} с` : 'Время —');
  text(byId('phase'), Number.isInteger(frame['фаза']) ? `Фаза 0x${frame['фаза'].toString(16).padStart(2, '0')}` : 'Фаза —');
  text(byId('status'), 'WRAM · точные позиции · связь установлена');
  byId('status').dataset.kind = 'live';
  byId('empty').hidden = true; roster.hidden = false;
  layer.setAttribute('visibility', 'visible'); layer.removeAttribute('aria-hidden');
  details();
}
// Это тот же рендерер, который вызывается при получении состояния трекера.
window.обновитьКарту = обновитьКарту;
async function poll() {
  if (busy) return;
  busy = true;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), STALE_MS);
  try {
    const response = await fetch('./positions_state.json', {cache: 'no-store', signal: controller.signal});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    обновитьКарту(await response.json());
  } catch (_error) {
    if (!current || Date.now() - lastUpdated > STALE_MS)
      unavailable('Связь потеряна. Повторяем подключение…', 'connection');
  } finally {
    clearTimeout(timeout); busy = false;
  }
}
if (location.protocol === 'file:') {
  unavailable('Откройте карту по адресу из консоли трекера', 'file');
} else {
  void poll();
  setInterval(() => {
    // Отдельная проверка свежести работает и пока fetch ожидает ответ.
    if (current && Date.now() - lastUpdated > STALE_MS)
      unavailable('Данные устарели: нет обновления более 2 с', 'stale');
    void poll();
  }, POLL_MS);
}
})();
</script>
</body>
</html>""".replace("__MATERIAL_STYLE__", material_style())


def _стиль_и_скрипт(реплей: bool) -> str:
    управление = """
  <div class="bar">
    <button id="play" class="md-action" type="button">Пауза</button>
    <input id="scrub" class="map-scrub" type="range" min="0" max="0" value="0" aria-label="Время повтора">
    <span id="hud"></span>
  </div>""" if реплей else ""
    скрипт = """
const D = __DATA__;
const REPLAY = __REPLAY__;
const W = 704, H = 256;
const svg = document.getElementById('field');
const NS = 'http://www.w3.org/2000/svg';
function el(n, a){
  const e = document.createElementNS(NS, n);
  for (const k in a) e.setAttribute(k, a[k]);
  return e;
}
function txt(x,y,s,size,color,anchor){
  const e = el('text',{x:x,y:y,fill:color,'font-size':size,
    'font-family':'system-ui,sans-serif','text-anchor':anchor||'middle',
    'dominant-baseline':'central'});
  e.textContent = s; return e;
}
const g = el('g',{}); svg.appendChild(g);
function draw(f){
  while (g.firstChild) g.removeChild(g.firstChild);
  const bx=f.m[0], by=f.m[1];
  for(const team of [1,2]){
    const c = f.b.filter(z=>z.kom===team);
    for(const b of c){
      g.appendChild(el('circle',{cx:bx,cy:by,r:b.dist,
        fill:'none',stroke: team===1?'#c0392b':'#2f6fd0',
        'stroke-width':1.5,'stroke-dasharray':'5 5',
        opacity: f.play ? 0.55 : 0.15}));
    }
  }
  for(const p of f.p){
    const color = p.kom===1?'#c0392b':'#2f6fd0';
    const op = Math.max(0.18, Math.min(1, p.u));
    g.appendChild(el('circle',{cx:p.x,cy:p.y,r:10,fill:color,
      stroke:'#ffffff','stroke-width':2,opacity:op}));
    g.appendChild(txt(p.x,p.y,String(p.pad),10,'#ffffff'));
  }
  const op = f.play ? 1 : 0.25;
  g.appendChild(el('circle',{cx:bx,cy:by,r:6,fill:'#ffffff',
    stroke:'#20262e','stroke-width':2,opacity:op}));
  if (f.play) g.appendChild(txt(bx,by-15,'мяч',11,'#20262e'));
  if (!f.play) g.appendChild(txt(352,20,'разводка / пауза / гол — мяч заморожен',
                                 13,'#7a4b12'));
  else if (f.kick) g.appendChild(txt(352,20,'ввод мяча — новая позиция',
                                     13,'#7a4b12'));
  const hud = document.getElementById('hud');
  if (hud) hud.textContent =
    f.t.toFixed(1)+' с  ·  '+f.c[0]+' '+f.s[0]+' : '+f.s[1]+' '+f.c[1]+
    (f.v? '  ·  владение: '+f.c[f.v-1] : '  ·  мяч свободен')+
    (f.play? '' : '  ·  НЕ ИГРА');
}
let idx=0, playing=true, last=0, acc=0;
if (REPLAY){
  const sc=document.getElementById('scrub'); sc.max=D.length-1;
  sc.addEventListener('input',()=>{ idx=+sc.value; draw(D[idx]); });
  document.getElementById('play').addEventListener('click',e=>{
    playing=!playing; e.target.textContent=playing?'Пауза':'Играть'; });
  function loop(ts){
    if(!last) last=ts;
    const dt=(ts-last)/1000; last=ts;
    if(playing){ acc+=dt*10; while(acc>=1){ acc-=1; idx=(idx+1)%D.length; } }
    document.getElementById('scrub').value=idx;
    draw(D[idx]);
    requestAnimationFrame(loop);
  }
  draw(D[0]); requestAnimationFrame(loop);
} else {
  draw(D);
}
""" .replace("__REPLAY__", "true" if реплей else "false")
    return управление, скрипт


def html(данные, реплей: bool) -> str:
    управление, скрипт = _стиль_и_скрипт(реплей)
    скрипт = скрипт.replace("__DATA__", json.dumps(данные, ensure_ascii=False,
                                                   separators=(",", ":")))
    обновление = "" if реплей else '<meta http-equiv="refresh" content="1">'
    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">{обновление}
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Goal 4 Tracker — позиции на поле</title>
<style>
  body{{margin:0;background:#f7f8f6;color:#20262e;
       font-family:system-ui,sans-serif;padding:18px}}
  .wrap{{max-width:900px;margin:0 auto}}
  h1{{font-size:16px;font-weight:500;margin:0 0 4px}}
  .sub{{font-size:12px;color:#5f6b62;line-height:1.6;margin-bottom:12px}}
  .card{{background:#ffffff;border:1px solid #dfe4df;border-radius:12px;
        padding:12px;margin-bottom:12px}}
  svg{{width:100%;height:auto;display:block;border-radius:8px}}
  .bar{{display:flex;align-items:center;gap:12px;font-size:13px;
       margin-top:10px;flex-wrap:wrap}}
  input[type=range]{{flex:1;min-width:180px}}
  button{{border:1px solid #dfe4df;background:#ffffff;border-radius:8px;
         padding:6px 12px;font-size:13px;cursor:pointer}}
  .legend{{font-size:12px;color:#5f6b62;line-height:1.7}}
  .sw{{display:inline-block;width:10px;height:10px;border-radius:50%;
      vertical-align:middle;margin:0 4px 0 10px}}
</style>{material_style()}</head><body class="material-page"><div class="wrap">
<h1>Позиции игроков на поле</h1>
<div class="sub"><b>Мяч — НЕ точная координата.</b> Отдельных координат мяча
в ОЗУ у хака нет: точку мы ставим по камере <code>$00EC–$00EF</code>, которая
следит за мячом с «резинкой» (мёртвая зона). Перевод в координаты поля
откалиброван по 5 парам «скриншот + дамп ОЗУ»: измерялись рамка миникарты
и центр маркера мяча. Сама игра рисует мяч на миникарте тоже по камере,
поэтому других координат у неё нет. Траектория слегка сглажена и отстаёт. На разводке, паузе
и после гола камера уезжает к центру — такие кадры помечены «НЕ ИГРА», мяч
заморожен, чтобы не было ложных телепортов.<br>
Точки игроков — <b>оценка</b>: среднее положение мяча за последние 20 с,
когда этот игрок был ближайшим к мячу. Пунктирное кольцо — дистанция до
ближайшего игрока команды (направление неизвестно). Бледные точки — данных
давно не было.</div>
<div class="card"><svg id="field" viewBox="0 0 704 256" role="img">
  <rect x="0" y="0" width="704" height="256" fill="#e8f3e2"/>
  <g fill="none" stroke="#ffffff" stroke-width="2">
    <rect x="4" y="4" width="696" height="248"/>
    <line x1="352" y1="4" x2="352" y2="252"/>
    <circle cx="352" cy="128" r="42"/>
    <rect x="4" y="58" width="72" height="140"/>
    <rect x="628" y="58" width="72" height="140"/>
  </g>
</svg>{управление}</div>
<div class="card legend">
  <span class="sw" style="background:#c0392b"></span>команда 1
  <span class="sw" style="background:#2f6fd0"></span>команда 2
  <span class="sw" style="background:#ffffff;border:2px solid #20262e"></span>мяч
  <br>Цифра в кружке — номер пада из <code>pads.json</code>.
  Точных координат всех 12 игроков в ОЗУ этого хака нет: объектные массивы
  оригинала обнулены, <code>$0668–$0673</code> не являются позициями.
</div>
</div><script>{скрипт}</script></body></html>"""


# ---------------------------------------------------------------------------
# Режимы
# ---------------------------------------------------------------------------

def прогон_дельт(путь: Path, выход: Path, шаг: int) -> int:
    if not путь.is_file():
        print(f"Нет файла дельт: {путь}")
        return 1
    память = bytearray(0x2000)
    карта = КартаПозиций()
    кадры = []
    номер = 0
    for строка in путь.open(encoding="utf-8"):
        запись = json.loads(строка)
        for ключ, значение in запись.get("д", {}).items():
            память[int(ключ, 16)] = значение
        t = float(запись.get("т", 0.0))
        карта.обработать(bytes(память), t)
        номер += 1
        if номер % шаг == 0:
            кадры.append(карта.снимок(bytes(память), t))
    if not кадры:
        print("В записи нет кадров")
        return 1
    выход.parent.mkdir(parents=True, exist_ok=True)
    выход.write_text(html(кадры, реплей=True), encoding="utf-8")
    print(f"[позиции] {путь.name}: {номер} кадров -> {len(кадры)} снимков")
    print(f"[позиции] {выход} ({выход.stat().st_size/1024:.0f} КБ)")
    return 0


def живой(выход: Path, пид: int | None, частота: float) -> int:
    import run_tracker as rt  # импорт здесь, чтобы --deltas работал без pymem

    подкл = rt.Подключение()
    try:
        подкл.подключиться(пид, ждать=False)
        подкл.дождаться_базы()
    except Exception as ошибка:
        print(f"[ошибка] {type(ошибка).__name__}: {ошибка}")
        print("Запустите Mednafen с игрой, либо укажите --pid N")
        return 1
    карта = КартаПозиций()
    выход.parent.mkdir(parents=True, exist_ok=True)
    print(f"[позиции] живая карта: {выход} (Ctrl+C — остановить)")
    начало = time.monotonic()
    try:
        while True:
            память = подкл.прочитать_кадр()
            t = time.monotonic() - начало
            карта.обработать(память, t)
            страница = html(карта.снимок(память, t), реплей=False)
            временный = выход.with_suffix(".tmp")
            временный.write_text(страница, encoding="utf-8")
            временный.replace(выход)
            time.sleep(max(0.05, 1.0 / частота))
    except KeyboardInterrupt:
        print("\n[позиции] остановлено")
    finally:
        подкл.остановить()
    return 0


def главная(argv: list[str] | None = None) -> int:
    п = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    п.add_argument("--deltas", type=Path, help="прогон записанных дельт ОЗУ")
    п.add_argument("--live", action="store_true", help="читать ОЗУ запущенного Mednafen")
    п.add_argument("--pid", type=int, default=None, help="PID mednafen.exe")
    п.add_argument("--out", type=Path, default=None, help="путь к HTML")
    п.add_argument("--step", type=int, default=5,
                   help="брать каждый N-й кадр из дельт (по умолч. 5)")
    п.add_argument("--rate", type=float, default=10.0,
                   help="опросов в секунду в живом режиме")
    н = п.parse_args(argv)
    if not н.deltas and not н.live:
        п.print_help()
        return 1
    if н.live:
        выход = н.out or (EXPORT / "positions_live.html")
        return живой(выход, н.pid, н.rate)
    выход = н.out or (EXPORT / "positions.html")
    return прогон_дельт(н.deltas, выход, max(1, н.step))


if __name__ == "__main__":
    raise SystemExit(главная())
