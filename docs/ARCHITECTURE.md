# Архитектура Goal 4 Tracker

> Current-state, evidence-first модель локального Windows-приложения. Описание основано на inspected коде и конфигурации; внешние runtime-допущения явно помечены `inferred` или `unknown`. Это не целевая архитектура и не план изменений.

## Диаграммы и доказательства

- [L1: системный контекст](diagrams/system-context.mmd)
- [L2/L3: модули и хранилища](diagrams/system-model.mmd)
- [Evidence: узлы, рёбра, source refs и confidence](diagrams/system-model.evidence.md)
- [Краткое пояснение и порядок чтения](diagrams/system-model.summary.md)

Стабильные ID в Mermaid совпадают с ID в evidence-каталоге. Confidence принимает только значения `high`, `medium`, `unknown`.

## Назначение и границы

Goal 4 Tracker локально наблюдает за Mednafen, читает игровую память и строит производную модель матча: счёт, владение, фазы, события, позиции, пространство, netplay roster и replay frames. Приложение публикует состояние через desktop UI и loopback HTTP, управляет минибатлами и сохраняет JSON/HTML/JSONL-артефакты.

Внутри границы `SYS_TRACKER`:

- Windows/Python composition root в `goal4.py`;
- attach и чтение памяти Mednafen;
- live capture и `СостояниеМатча`;
- netplay observation;
- локальный HTTP API и frontend assets;
- Tkinter dashboard и Edge stream-window management;
- telemetry codec, offline runner, archive, mini-battle store и replay generation;
- локальные файлы в каталоге экспорта.

Снаружи границы:

- `EXT_MEDNAFEN` — внешний эмулятор и владелец raw RAM/WRAM;
- `EXT_BROWSER` — внешний браузер/Edge, исполняющий frontend;
- `EXT_OBS` — внешний презентатор;
- файловая система и Windows process/window APIs как инфраструктурные границы.

Облачная backend-инфраструктура, удалённый API и сетевое управление игрой в inspected path отсутствуют. `netplay_players.py` читает локальную память процессов и TCP connection table, но не пишет в Mednafen и не управляет netplay-соединением (`netplay_players.py:3`). Запуск Mednafen трекером возможен, но не является обязательным: основной live-путь умеет подключаться к уже работающему процессу (`run_tracker.py:754`, `desktop_dashboard.py:416`).

## Акторы

| ID | Актор | Роль | Доказательство |
|---|---|---|---|
| `ACT_OPERATOR` | Оператор | Запускает/останавливает сбор, управляет минибатлом, desktop/stream UI и настройками. | `desktop_dashboard.py:453`, `frontend/app.js:438` |
| `EXT_MEDNAFEN` | Mednafen | Выполняет игру, владеет RAM/WRAM и локальным netplay-состоянием. | `run_tracker.py:703`, `run_tracker.py:754`, `netplay_players.py:3` |
| `EXT_BROWSER` | Браузер / Edge | Получает HTTP snapshots и отображает UI; Edge используется для app-mode stream-окна. | `tracker_web.py:262`, `stream_window.py:78`, `frontend/app.js:426` |
| `EXT_OBS` | OBS | Презентует `/obs` browser source и, согласно setup-инструкциям, захватывает окно игры. Фактический внешний runtime — inferred. | `tracker_web.py:383`, `frontend/index.html:141` |

## Контейнеры и модули

| ID | Модуль / файл | Ответственность |
|---|---|---|
| `MOD_MEMORY` | `run_tracker.py` | `Подключение`, поиск PID/базы памяти, attach, чтение 8192 байт RAM и условное чтение 8192 байт WRAM. |
| `MOD_MONITOR` | `goal4.py:5046` | `ЖивойМонитор`: главный live loop, WRAM-кэш, map publication, netplay thread, delta recording, autosave/finalization. |
| `MOD_STATE` | `goal4.py:700` | `СостояниеМатча`: авторитетная текущая производная модель матча. |
| `MOD_SPATIAL` | `positions.py`, `goal4.py` | Точные XYZ из WRAM, estimated camera path, пространственное накопление и map/replay renderer. |
| `MOD_NETPLAY` | `netplay_players.py` | Read-only roster/server observation по локальным процессам Mednafen. |
| `MOD_CODEC` | `telemetry.py`, `goal4.py:5429` | Versioned RAM/WRAM full/delta codec и последовательный offline runner. |
| `MOD_WEB` | `tracker_web.py` | `TrackerWeb`: опубликованные snapshots, connection/control state, loopback HTTP, command validation и background publisher. |
| `MOD_STORE` | `minibattle.py` | `MiniBattleStore`: состояние серии, bindings, rotation, match aggregates и persistence. |
| `MOD_ARCHIVE` | `match_archive.py` | `АрхивМатчей`: независимый плоский архив финальных матчей и индексы. |
| `MOD_REPLAY` | `match_replay.py` | Автономный HTML replay из сохранённых frames/events/spatial/netplay. |
| `MOD_TK` | `desktop_dashboard.py` | Tkinter UI, worker thread и очереди команд/snapshots. |
| `MOD_FRONTEND` | `frontend/` | Browser SPA, CSS/JS, API polling, commands, broadcast/OBS views. |
| `MOD_STREAM` | `stream_window.py` | Edge app-mode launch, отдельный profile, window-follow, hotkeys и crop/alignment. |

## Поток данных

### Live capture

1. Composition root выбирает режим, настройки и export. В live-режиме создаётся `TrackerWeb`, затем desktop, browser или stream presentation, после чего запускается capture loop (`goal4.py:5686`, `goal4.py:5799`, `goal4.py:5836`).
2. `Подключение` подключается к выбранному/найденному Mednafen PID и находит базовый адрес RAM. RAM read возвращает ровно 8192 байт; transient partial read повторяется один раз (`run_tracker.py:754`, `run_tracker.py:820`, `run_tracker.py:881`).
3. Главный цикл `ЖивойМонитор` опрашивает память с настраиваемой частотой, по умолчанию 30 Гц. Перед обработкой матча `_обновить_карту` пытается прочитать WRAM и построить точную карту (`goal4.py:5098`, `goal4.py:5321`, `goal4.py:5606`).
4. WRAM читается только при подтверждённом fingerprint Mednafen, корректных module base/size, размере WRAM и handler code; иначе возвращается ошибка и live-путь продолжает работать без точных координат (`run_tracker.py:893`, `run_tracker.py:901`).
5. Кадр передаётся в `СостояниеМатча.обработать(кадр, t, wram)`. Модель обновляет счёт/teams, environment, время, фазы, владение, пады, bans, replay frames и границы матчей (`goal4.py:997`).
6. При наличии WRAM `positions.точные_позиции` декодирует 12 игроков и мяч; результат наблюдается `SpatialAnalysis`. Без WRAM используется отдельный estimated camera-based путь, а не точные координаты (`goal4.py:1129`, `positions.py:68`, `positions.py:138`).
7. `СостояниеМатча` формирует compact `сводка()` и полный `отчёт()`. Полный отчёт включает replay frames, ход матча, события, пространство, netplay, diagnostics и limitations (`goal4.py:3105`, `goal4.py:3204`).

### События, пространство и netplay

- Событийный журнал и match log являются производными от истории кадров и game flags. Личные события в коде явно описаны как оценка по истории/proximity; это не прямое считывание семантики каждого действия из ROM (`goal4.py:1859`, `goal4.py:3419`).
- Территория накапливается по времени наблюдения; точные нормализованные координаты используются при доступности WRAM, иначе применяется camera fallback (`goal4.py:1867`).
- Pad map читается из WRAM `$1800..$180B`; `$FF` обозначает пустой порт. Классификация `человек/бот/неизвестно` является эвристикой по наличию pad и факту инициализации map (`goal4.py:1223`, `goal4.py:5118`).
- Netplay roster опрашивается отдельным daemon thread, по умолчанию каждые 5 секунд. Снимок добавляется в отчёты и используется для nickname mapping, но не меняет raw game memory (`goal4.py:5139`, `goal4.py:5619`, `netplay_players.py:652`).

### Web, Tk и Edge

- `TrackerWeb.publish_live` принимает snapshot на capture thread, делает immutable copy/reference snapshot и передаёт работу condition-variable publisher worker. Хранится только newest pending complete snapshot (`tracker_web.py:171`).
- Positions публикуются независимо через отдельный lock, чтобы map update не ждал archive/mini-battle file writes (`tracker_web.py:249`).
- Основной browser UI опрашивает `/api/state` каждые 1200 ms и отправляет команды в `/api/command`. Точная карта отдельно опрашивает `positions_state.json` каждые 33 ms. WebSocket/SSE transport в inspected frontend не используется (`frontend/app.js:432`, `frontend/app.js:579`, `positions.py:419`, `positions.py:571`).
- Tkinter dashboard не выполняет backend-работу в Tk event loop: worker thread вызывает `app.command`/`app.snapshot`, а результаты возвращаются через очередь; snapshots запрашиваются примерно каждые 0.8 s (`desktop_dashboard.py:349`, `desktop_dashboard.py:362`).
- `StreamWindow` запускает Edge в app-mode с URL `?view=stream&dock=...` и отдельным profile `<export>/stream-browser`. Follow thread находит окна Edge/Mednafen, регистрирует hotkeys и выполняет crop/alignment (`stream_window.py:78`, `stream_window.py:94`).
- `/obs` отдаёт frontend в broadcast/obs mode. Setup UI предписывает OBS browser source 1920×1080 и захват окна Mednafen; сама внешняя OBS-реализация не подтверждена кодом (`tracker_web.py:383`, `frontend/index.html:141`).

### Persistence и replay

- При включённой записи monitor кодирует RAM/WRAM через `telemetry.FrameEncoder` и добавляет JSONL records в `export/match_deltas.jsonl` (`goal4.py:5218`, `goal4.py:5264`, `telemetry.py:67`).
- `TrackerWeb` сохраняет контрольный полный snapshot в `export/current_match.json`; monitor отдельно атомарно публикует `positions_state.json`, а при работе без `TrackerWeb` — legacy `live_state.json`/`live.html` (`tracker_web.py:192`, `goal4.py:5123`, `goal4.py:5199`).
- `АрхивМатчей` сохраняет каждый `матч_uid` в `export/matches/<...>`: JSON report, text log, HTML report, optional heatmap, session index и archive index (`match_archive.py:343`).
- `MiniBattleStore` сохраняет производное состояние серии в `export/minibattles/<id>/minibattle.json`, pointer `current.json` и replay frames отдельно в `replays/<sha256(uid)>.json` (`minibattle.py:93`, `minibattle.py:128`, `minibattle.py:161`).
- Финальный root report включает `match_replay.html`, построенный renderer без live server/CDN. Mini-battle replay route также собирает HTML из сохранённых replay frames (`goal4.py:4824`, `match_replay.py:9`, `tracker_web.py:348`).

### Offline-путь

`--deltas` не требует запущенного Mednafen. Runner создаёт новый `СостояниеМатча`, при необходимости один раз получает netplay snapshot, читает JSONL, декодирует записи общим `FrameDecoder` и последовательно вызывает тот же `обработать(память, stamp, wram)`. По завершении строятся архив, root report и replay artifacts (`goal4.py:5429`, `goal4.py:5473`, `goal4.py:5486`, `goal4.py:5490`, `goal4.py:5502`).

## Ownership данных

| Данные | Владелец | Кто изменяет | Кто потребляет |
|---|---|---|---|
| Raw RAM/WRAM и игровой process state | `EXT_MEDNAFEN` | Mednafen | `MOD_MEMORY`, `MOD_NETPLAY` |
| Транзитные RAM/WRAM frames и connection | `MOD_MONITOR` / `Подключение` | Capture loop | `MOD_STATE`, `MOD_CODEC`, map publication |
| Текущая производная матчевая модель | `MOD_STATE` (`СостояниеМатча`) | Live loop или offline runner | Monitor, report/archive/replay, `TrackerWeb` |
| Опубликованные live/report/control snapshots | `MOD_WEB` (`TrackerWeb`) | Publisher worker, HTTP command handler | Browser, Tk, HTTP clients |
| Netplay roster snapshot | `MOD_NETPLAY` → `MOD_MONITOR` | Read-only observer thread | Match report, nickname mapping |
| Агрегаты и bindings минибатла | `MOD_STORE` | `TrackerWeb.publish/command/observe_match` | Browser/Tk snapshots, archive listing |
| Финальные match artifacts | `MOD_ARCHIVE`, `MOD_REPLAY` | Autosave/finalization | Browser archive/replay, файловая система |
| Frontend presentation state | `MOD_FRONTEND` / `EXT_BROWSER` | Пользовательский UI и polling | Только отображение и команды |

Frontend не владеет авторитетным backend-состоянием. UI-only showcase data (`frontend/app.js:534`) не являются evidence для backend event simulation или match state.

## Синхронные и асинхронные границы

| Граница | Режим | Подтверждённое поведение |
|---|---|---|
| Mednafen → memory adapter | synchronous polling | RAM read выполняется в live loop; WRAM read выполняется перед state update. |
| Memory adapter → `СостояниеМатча` | synchronous | Frame processing и spatial observation выполняются последовательно в capture thread. |
| Netplay observer → monitor | asynchronous daemon polling | Отдельный thread периодически заменяет roster snapshot. |
| Monitor → `TrackerWeb` full snapshots | asynchronous queue | Condition + publisher worker; capture thread только замораживает/передаёт snapshot. |
| Monitor → `TrackerWeb` positions | synchronous in-memory lock | Независимый positions lock и deep copy. |
| HTTP clients ↔ `TrackerWeb` | asynchronous request/response | `ThreadingHTTPServer`; browser polling, без push channel. |
| Tk UI ↔ `TrackerWeb` | asynchronous queues / in-process calls | Worker thread вызывает backend; Tk loop опрашивает result queue. |
| Tk → Edge stream window | asynchronous process/thread | Edge process и window-follow daemon. |
| Live telemetry → JSONL | synchronous append | Encoding и append выполняются в capture loop при записи. |
| Offline JSONL → `СостояниеМатча` | sequential batch | Декодирование и processing идут по порядку записей. |
| Archive/mini-battle/replay writes | synchronous file I/O | Temporary file + `os.replace`/`Path.replace`; publisher worker выносит checkpoint write с capture thread. |

## Локальный HTTP

`TrackerWeb.start` создаёт `ThreadingHTTPServer` на `127.0.0.1`; при занятом явно заданном OBS-порту выбирается ephemeral port (`tracker_web.py:262`, `tracker_web.py:423`).

| Route | Назначение |
|---|---|
| `/`, `/app.css`, `/app.js`, `/obs` | SPA assets и broadcast/OBS view. |
| `/api/state` | Полный published snapshot для browser polling. |
| `/positions_state.json` | Независимый exact-map snapshot. |
| `/api/command` | POST commands: exit/reconnect/series actions и другие управляющие действия. |
| `/archive`, `/archive/<id>` | Список и представление минибатлов. |
| `/matches/<series>/<uid>/...` | Report, replay, log pages минибатла. |
| `/positions_live.html`, `/live_state.json`, `/legacy.html` | Legacy live artefacts. |

Контроль доступа: Host allowlist на GET/POST; POST дополнительно проверяет Origin и per-process `X-Tracker-Token`; размер command payload ограничен 16384 байтами; ответы отправляют `Cache-Control: no-store` (`tracker_web.py:265`, `tracker_web.py:270`, `tracker_web.py:394`).

Legacy `СерверКарты` также bind loopback и проверяет Host, но обслуживает только статичные live/map файлы (`goal4.py:4993`). Его достижимость из всех primary entry points не подтверждена.

## Файловое хранилище

| Путь | Владелец / смысл |
|---|---|
| `export/match_deltas.jsonl` | Optional raw telemetry recording для offline playback. |
| `export/current_match.json` | Checkpoint полного матчевого report от `TrackerWeb`. |
| `export/positions_state.json` | Последний exact-map snapshot; atomic replacement. |
| `export/live_state.json`, `live.html`, `positions_live.html` | Live/legacy artefacts; основной web path может не использовать их как источник API. |
| `export/match_report.json`, `match_report.html`, `match_log.txt`, `match_replay.html` | Корневые финальные artifacts последнего завершённого live/offline-прогона; автоархив отдельного матча их не обновляет. |
| `export/matches/session.json`, `matches/index.html`, `matches/<...>/` | Плоский постоянный архив матчей. |
| `export/minibattles/current.json`, `minibattles/<id>/` | Указатель текущей серии, compact series state и отдельные replay JSON. |
| `export/stream-browser/` | Отдельный Edge profile; lifecycle содержимого кодом не описан. |
| `export/tracker.lock` | OS lock, предотвращающий два `TrackerWeb` с одним export directory. |
| `ram_discovery.json` | Диагностика обнаружения RAM при соответствующем пути adapter. |

## Подтверждённые связи

Ключевые связи с прямым code evidence:

- `E_MEDNAFEN_TRACKER_MEMORY`: RAM/WRAM и local process state читаются adapter (`run_tracker.py:881`, `run_tracker.py:893`).
- `E_MEMORY_FRAME_CAPTURE` / `E_MONITOR_STATE_FRAME`: live loop передаёт кадры в `СостояниеМатча` (`goal4.py:5321`, `goal4.py:5328`).
- `E_STATE_SPATIAL_OBSERVE`: exact/estimated positions поступают в пространственный анализ (`goal4.py:1129`).
- `E_NETPLAY_MONITOR_SNAPSHOT`: roster observation работает в отдельном thread (`goal4.py:5139`).
- `E_MONITOR_WEB_PUBLISH`: monitor публикует report/live/positions snapshots (`goal4.py:5151`, `tracker_web.py:171`).
- `E_WEB_STORE_UPDATE`: published reports и commands обновляют mini-battle store (`tracker_web.py:151`, `minibattle.py:203`).
- `E_MONITOR_CODEC_ENCODE` / `E_DELTAS_CODEC_READ`: один codec обслуживает live recording и offline playback (`telemetry.py:29`, `telemetry.py:67`, `goal4.py:5486`).
- `E_STATE_ARCHIVE_REPORT` / `E_STORE_MINIBATTLE_WRITE`: match state порождает независимые archive и series persistence (`match_archive.py:343`, `minibattle.py:128`).

Полный перечень рёбер, режимов, source refs и confidence находится в evidence-каталоге.

## Неизвестные и inferred области

| Область | Статус | Основание |
|---|---|---|
| Mednafen builds кроме подтверждённого WRAM fingerprint | `unknown` | `run_tracker.py:901` |
| Фактический OBS runtime, scenes и capture pipeline | `unknown` / inferred | Есть `/obs` и setup instructions: `tracker_web.py:383`, `frontend/index.html:141` |
| Lifecycle Edge `stream-browser` profile | `unknown` | Известен только путь и launch flags: `stream_window.py:86` |
| Primary-entry-point достижимость legacy `СерверКарты` | `unknown` | Создаётся только при `self.web is None`: `goal4.py:5239` |
| ROM-confirmed field boundaries | `unknown` | Разметка явно названа условной: `positions.py:395` |
| Точность inferred personal events | `unknown` | Ограничения перечислены в отчёте: `goal4.py:3419` |
| Точность классификации контроллеров | `unknown` | Эвристика по pad presence: `goal4.py:5118` |
| Иные deployment/runtime топологии | `unknown` | Inspected path — локальный Windows и loopback HTTP: `tracker_web.py:423`, `goal4.py:5836` |

Эти области не заполняются предположениями и не выдаются за подтверждённое backend-поведение.
