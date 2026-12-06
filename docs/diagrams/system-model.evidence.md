# Evidence каталог системной модели

Каталог связывает стабильные ID из `system-context.mmd` и `system-model.mmd` с текущим кодом. `sourceRefs` указаны относительно корня репозитория в формате `path:line` и являются точками входа в доказательство, а не полным call trace.

## Правила интерпретации

- `high` — связь или владение данными непосредственно подтверждены кодом/конфигурацией.
- `medium` — интеграция подтверждена частично или является обоснованным выводом из кода и setup-инструкций.
- `unknown` — в inspected code нет достаточного доказательства; вывод не делается.
- Сплошные стрелки — подтверждённый поток данных/управления. Пунктир — offline-путь, необязательный запуск или inferred внешнее поведение.
- UI-данные не являются источником истины для backend. Демонстрационный showcase во `frontend/app.js:534` не моделируется как backend-поведение.

## Узлы

| ID | View | Имя | Ответственность / ownership | sourceRefs | Confidence |
|---|---|---|---|---|---|
| `ACT_OPERATOR` | L1 | Оператор | Управляет трекером через Tkinter или браузерные команды; не владеет матчевым состоянием. | `desktop_dashboard.py:453`, `frontend/app.js:438` | high |
| `EXT_MEDNAFEN` | L1/L2 | Mednafen | Внешний процесс; владеет живой игровой памятью RAM/WRAM и netplay-состоянием. Трекер обычно подключается к существующему PID. | `run_tracker.py:703`, `run_tracker.py:754`, `netplay_players.py:3` | high |
| `EXT_BROWSER` | L1/L2 | Браузер / Edge | Внешний HTTP-клиент и презентационный рендерер; Edge может запускаться в app-mode с отдельным профилем. | `tracker_web.py:262`, `stream_window.py:78`, `frontend/app.js:426` | high |
| `EXT_OBS` | L1/L2 | OBS | Внешний презентатор. Код подтверждает URL `/obs` и инструкции источника «Браузер»; фактическая внешняя конфигурация и захват остаются inferred. | `tracker_web.py:383`, `frontend/index.html:141` | medium |
| `SYS_TRACKER` | L1 | Goal 4 Tracker | Локальное Windows-приложение: composition root, live capture, derivation, локальный HTTP, desktop UI и persistence. | `goal4.py:5836`, `goal4.py:5686`, `desktop_dashboard.py:679` | high |
| `MOD_MEMORY` | L3 | Memory adapter | `Подключение`: поиск/attach процесса, обнаружение базы RAM, синхронное чтение 8192 байт RAM и условное чтение 8192 байт WRAM. | `run_tracker.py:703`, `run_tracker.py:820`, `run_tracker.py:881`, `run_tracker.py:893` | high |
| `MOD_MONITOR` | L3 | Live monitor | `ЖивойМонитор`: цикл захвата, WRAM-кэш, публикация, netplay thread, delta recording, autosave и finalization. | `goal4.py:5046`, `goal4.py:5139`, `goal4.py:5218`, `goal4.py:5264` | high |
| `MOD_STATE` | L3 | `СостояниеМатча` | Авторитетная производная модель текущего матча: счёт, владение, фазы, пады, события, пространство, replay frames, границы матчей. | `goal4.py:700`, `goal4.py:997`, `goal4.py:2686`, `goal4.py:3204` | high |
| `MOD_SPATIAL` | L3 | Positions / SpatialAnalysis | Точные XYZ 12 игроков и мяча из WRAM; накопление пространства; camera-based estimated fallback при отсутствии точных данных. | `positions.py:68`, `positions.py:138`, `goal4.py:1129`, `goal4.py:1130` | high |
| `MOD_NETPLAY` | L3 | Netplay observer | Read-only наблюдение за локальными процессами Mednafen, roster и TCP connection table; не пишет в процесс и не управляет сетью. | `netplay_players.py:3`, `netplay_players.py:522`, `netplay_players.py:652` | high |
| `MOD_CODEC` | L3 | Telemetry codec / offline runner | Общий versioned RAM/WRAM full/delta codec и последовательный offline decoder, питающий тот же `СостояниеМатча`. | `telemetry.py:4`, `telemetry.py:8`, `telemetry.py:29`, `telemetry.py:55`, `goal4.py:5429` | high |
| `MOD_WEB` | L2/L3 | `TrackerWeb` | Владелец опубликованных snapshots, connection/control state и локального HTTP API; не читает emulator threads напрямую. | `tracker_web.py:1`, `tracker_web.py:44`, `tracker_web.py:151`, `tracker_web.py:214`, `tracker_web.py:394` | high |
| `MOD_STORE` | L3 | `MiniBattleStore` | Владелец производного состояния серии минибатлов, bindings, rotation, match aggregates и их persistence. | `minibattle.py:42`, `minibattle.py:128`, `minibattle.py:203`, `minibattle.py:291` | high |
| `MOD_ARCHIVE` | L3 | `АрхивМатчей` | Владелец плоского архива матчей `export/matches`, session index и replace-by-UID сохранением. | `match_archive.py:295`, `match_archive.py:343`, `match_archive.py:407` | high |
| `MOD_REPLAY` | L3 | Replay renderer | Строит автономный HTML replay из frames/events/spatial/netplay; не является live transport. | `match_replay.py:1`, `match_replay.py:9`, `match_replay.py:89` | high |
| `MOD_TK` | L3 | Tkinter dashboard | Desktop presentation/control surface; worker thread и очереди отделяют Tk event loop от `TrackerWeb` вызовов. | `desktop_dashboard.py:50`, `desktop_dashboard.py:349`, `desktop_dashboard.py:362`, `desktop_dashboard.py:679` | high |
| `MOD_FRONTEND` | L3 | Browser frontend | Статические SPA assets, polling `/api/state`, команды `/api/command`; точная карта отдельно опрашивает `positions_state.json`. | `frontend/index.html:1`, `frontend/app.js:426`, `frontend/app.js:438`, `positions.py:419`, `positions.py:571` | high |
| `MOD_STREAM` | L3 | Stream window | Запуск Edge app-mode, отдельный profile, window-follow thread, hotkeys и crop/alignment игрового окна. | `stream_window.py:78`, `stream_window.py:94`, `desktop_dashboard.py:435` | high |
| `STORE_DELTAS` | Storage | Telemetry deltas | `export/match_deltas.jsonl`: optional live recording сырых RAM/WRAM full/delta records для offline playback. | `goal4.py:5264`, `telemetry.py:67` | high |
| `STORE_LIVE` | Storage | Live / checkpoint files | `positions_state.json`, `live_state.json`, `live.html`, `current_match.json`; владельцы разделены между monitor и `TrackerWeb`. | `goal4.py:5123`, `goal4.py:5199`, `tracker_web.py:192` | high |
| `STORE_MATCH` | Storage | Match artifacts | Корневые `match_report.json/html`, `match_log.txt`, `match_replay.html` и плоский архив `export/matches/<...>`. | `goal4.py:4804`, `match_archive.py:299`, `match_archive.py:372`, `match_replay.py:89` | high |
| `STORE_MINIBATTLE` | Storage | MiniBattle series | `export/minibattles/current.json`, `<id>/minibattle.json` и `<id>/replays/<sha256(uid)>.json`. | `minibattle.py:46`, `minibattle.py:93`, `minibattle.py:161` | high |

## Рёбра

| ID | From | To | Режим / граница | Протокол / данные | Подтверждённый смысл | sourceRefs | Confidence |
|---|---|---|---|---|---|---|---|
| `E_OPERATOR_CONTROL` | `ACT_OPERATOR` | `SYS_TRACKER` | sync / async UI | Tk callbacks, HTTP commands | Оператор запускает/останавливает сбор, управляет серией и desktop/stream UI. | `desktop_dashboard.py:453`, `frontend/app.js:445`, `tracker_web.py:106` | high |
| `E_TRACKER_MEDNAFEN_ATTACH` | `SYS_TRACKER` | `EXT_MEDNAFEN` | sync process attach | PID, process handle | Подключение к выбранному или найденному существующему `mednafen.exe`. | `run_tracker.py:754`, `goal4.py:5686` | high |
| `E_TRACKER_MEDNAFEN_LAUNCH` | `SYS_TRACKER` | `EXT_MEDNAFEN` | async optional | process launch | Необязательный запуск эмулятора и ROM из desktop/adapter; не обязателен для live-пути. | `run_tracker.py:727`, `desktop_dashboard.py:416` | high |
| `E_MEDNAFEN_TRACKER_MEMORY` | `EXT_MEDNAFEN` | `SYS_TRACKER` / `MOD_MEMORY` | sync polling | ReadProcessMemory / RAM / WRAM / local process state | Источник сырой памяти и netplay roster; на L1 ведёт в систему, на L2/L3 — в memory adapter. WRAM читается только после fingerprint/validation. | `run_tracker.py:881`, `run_tracker.py:893`, `netplay_players.py:5` | high |
| `E_TRACKER_BROWSER_UI` | `SYS_TRACKER` / `MOD_FRONTEND` | `EXT_BROWSER` | async HTTP pull | loopback HTTP, HTML/JS/JSON | На L1 система отдаёт UI; на L2/L3 frontend исполняется в браузере и получает SPA/API от `TrackerWeb`. | `tracker_web.py:262`, `tracker_web.py:286`, `tracker_web.py:365`, `frontend/app.js:432` | high |
| `E_BROWSER_TRACKER_CONTROL` | `EXT_BROWSER` | `SYS_TRACKER` / `MOD_WEB` | async HTTP request | POST `/api/command`, token | Браузер отправляет управляющие команды; на L2/L3 их принимает `TrackerWeb`, который проверяет Host/Origin/token. | `frontend/app.js:438`, `tracker_web.py:394` | high |
| `E_TRACKER_OBS_SOURCE` | `SYS_TRACKER` / `MOD_WEB` | `EXT_OBS` | async HTTP / inferred consumer | `/obs`, browser source URL | На L1 источник ведёт от системы, на L2/L3 — от `TrackerWeb`; setup UI предписывает OBS browser source 1920×1080. | `tracker_web.py:383`, `frontend/index.html:141` | medium |
| `E_OBS_MEDNAFEN_CAPTURE` | `EXT_OBS` | `EXT_MEDNAFEN` | external / inferred | window capture | Внешний захват окна Mednafen следует из setup-инструкций; код OBS не inspected. | `frontend/index.html:141` | medium |
| `E_MEMORY_FRAME_CAPTURE` | `MOD_MEMORY` | `MOD_MONITOR` | sync live loop | bytes, timestamp | Monitor получает RAM frame; отдельно `_обновить_карту` получает WRAM. | `goal4.py:5098`, `goal4.py:5321`, `run_tracker.py:881` | high |
| `E_MONITOR_STATE_FRAME` | `MOD_MONITOR` | `MOD_STATE` | sync live loop | RAM, t, optional WRAM | Каждый принятый кадр проходит через `СостояниеМатча.обработать`. | `goal4.py:5328`, `goal4.py:997` | high |
| `E_STATE_SPATIAL_OBSERVE` | `MOD_STATE` | `MOD_SPATIAL` | sync derivation | exact/estimated coordinates, t | Точные позиции декодируются при наличии WRAM; пространство наблюдается в том же кадре. | `goal4.py:1129`, `goal4.py:1130`, `positions.py:68` | high |
| `E_NETPLAY_MONITOR_SNAPSHOT` | `MOD_NETPLAY` | `MOD_MONITOR` | async daemon polling | roster JSON | Отдельный thread повторяет `netplay.собрать()` с интервалом настройки. | `goal4.py:5139`, `goal4.py:5272`, `netplay_players.py:652` | high |
| `E_MONITOR_WEB_PUBLISH` | `MOD_MONITOR` | `MOD_WEB` | async queue + sync positions lock | report/live/positions snapshots | Полные snapshots публикуются через condition/publisher worker; positions идут независимо. | `goal4.py:5123`, `goal4.py:5151`, `tracker_web.py:171`, `tracker_web.py:249` | high |
| `E_WEB_STORE_UPDATE` | `MOD_WEB` | `MOD_STORE` | sync under lock / publisher worker | match reports, commands, names | `TrackerWeb` обновляет минибатл и предоставляет его aggregate snapshots. | `tracker_web.py:106`, `tracker_web.py:151`, `tracker_web.py:214`, `minibattle.py:203` | high |
| `E_WEB_LIVE_CHECKPOINT` | `MOD_WEB` | `STORE_LIVE` | async publisher worker | `current_match.json` | Контрольный snapshot записывается фоновым publisher, не capture thread. | `tracker_web.py:192`, `tracker_web.py:208` | high |
| `E_MONITOR_LIVE_FILES` | `MOD_MONITOR` | `STORE_LIVE` | sync file I/O, throttled | `positions_state.json`, legacy live files | Monitor атомарно заменяет map/live файлы; disk map write ограничен примерно 10 Hz при web. | `goal4.py:5123`, `goal4.py:5199` | high |
| `E_WEB_FRONTEND_HTTP` | `MOD_WEB` | `MOD_FRONTEND` | async HTTP request/response | static assets, JSON API | HTTP handler отдаёт frontend assets и API, а frontend исполняется в браузере. | `tracker_web.py:286`, `tracker_web.py:365`, `frontend/app.js:432` | high |
| `E_WEB_TK_SNAPSHOT` | `MOD_WEB` | `MOD_TK` | in-process queue | snapshot dict | Worker thread вызывает `app.snapshot()`; Tk loop получает результат через очередь. | `desktop_dashboard.py:349`, `desktop_dashboard.py:362` | high |
| `E_TK_WEB_COMMAND` | `MOD_TK` | `MOD_WEB` | in-process queue | action/payload | Desktop ставит команды в очередь; worker вызывает `app.command`. | `desktop_dashboard.py:349`, `desktop_dashboard.py:453` | high |
| `E_TK_STREAM_LAUNCH` | `MOD_TK` | `MOD_STREAM` | sync request | open stream action | Desktop создаёт `StreamWindow` и запускает его либо fallback browser URL. | `desktop_dashboard.py:435` | high |
| `E_STREAM_EDGE_LAUNCH` | `MOD_STREAM` | `EXT_BROWSER` | async process + daemon | Edge app-mode URL, profile | Edge запускается с `?view=stream&dock=...` и отдельным `stream-browser` profile. | `stream_window.py:78`, `stream_window.py:86` | high |
| `E_MONITOR_CODEC_ENCODE` | `MOD_MONITOR` | `MOD_CODEC` | sync live loop | RAM/WRAM/t/frame number | При записи monitor кодирует full/delta telemetry record. | `goal4.py:5218`, `telemetry.py:67` | high |
| `E_CODEC_DELTAS_WRITE` | `MOD_CODEC` | `STORE_DELTAS` | sync append | JSONL | Записи добавляются в `export/match_deltas.jsonl`. | `goal4.py:5264`, `goal4.py:5221` | high |
| `E_DELTAS_CODEC_READ` | `STORE_DELTAS` | `MOD_CODEC` | offline sequential batch | JSONL | Offline runner читает файл без эмулятора и декодирует записи общим decoder. | `goal4.py:5429`, `goal4.py:5473`, `goal4.py:5486` | high |
| `E_CODEC_STATE_OFFLINE` | `MOD_CODEC` | `MOD_STATE` | offline sequential | RAM, WRAM, timestamp | Декодированные кадры поступают в тот же `СостояниеМатча`, что и live capture. | `goal4.py:5438`, `goal4.py:5490` | high |
| `E_STATE_ARCHIVE_REPORT` | `MOD_STATE` | `MOD_ARCHIVE` | sync on completion/finalization | match report | Autosave/finalization передаёт отчёт в плоский архив; `матч_uid` задаёт replacement identity. | `goal4.py:5075`, `match_archive.py:343` | high |
| `E_ARCHIVE_MATCH_WRITE` | `MOD_ARCHIVE` | `STORE_MATCH` | sync atomic file I/O | JSON/TXT/HTML/index | Архив пишет per-match artefacts, session index и HTML index через atomic replacement. | `match_archive.py:372`, `match_archive.py:407`, `match_archive.py:409` | high |
| `E_STATE_REPLAY_REPORT` | `MOD_STATE` | `MOD_REPLAY` | sync finalization | replay frames/events/spatial/netplay | Финальный отчёт содержит данные для автономного replay renderer. | `goal4.py:4824`, `goal4.py:3204`, `match_replay.py:9` | high |
| `E_REPLAY_MATCH_WRITE` | `MOD_REPLAY` | `STORE_MATCH` | sync atomic file I/O | `match_replay.html` | Root artifacts сохраняют автономный replay HTML через temporary replacement. | `match_replay.py:89`, `match_replay.py:94` | high |
| `E_STORE_MINIBATTLE_WRITE` | `MOD_STORE` | `STORE_MINIBATTLE` | sync atomic file I/O | series JSON, replay JSON | MiniBattleStore сохраняет compact series state, pointer и отдельные replay frames. | `minibattle.py:93`, `minibattle.py:128`, `minibattle.py:161` | high |

## Неизвестные и inferred области

| ID | Область | Что известно | Чего нет в доказательствах | sourceRefs | Confidence |
|---|---|---|---|---|---|
| `U_MEDNAFEN_BUILDS` | Поддерживаемые сборки Mednafen | WRAM read разрешён только при fingerprint `39bcb622bdfd0c67358546759b74c1f8` и проверках mapping/handlers. | Совместимость других сборок и поведение fallback вне этой проверки. | `run_tracker.py:901`, `run_tracker.py:929` | unknown |
| `U_OBS_RUNTIME` | Фактическая работа OBS | Есть `/obs` route и инструкции browser source/window capture. | Конкретная OBS-конфигурация, сцены, capture pipeline и runtime-поведение. | `tracker_web.py:383`, `frontend/index.html:141` | unknown |
| `U_EDGE_PROFILE` | Жизненный цикл Edge profile | Код задаёт `<export>/stream-browser` и app-mode launch. | Очистка, миграция, блокировки и долговечность содержимого профиля. | `stream_window.py:86` | unknown |
| `U_LEGACY_MAP_ENTRY` | Достижимость legacy `СерверКарты` | Legacy server создаётся только когда `self.web is None`; основной UI создаёт `TrackerWeb`. | Доступность legacy server из всех primary entry points и packaged modes. | `goal4.py:5239`, `tracker_web.py:44`, `goal4.py:5836` | unknown |
| `U_FIELD_BOUNDARIES` | Границы разметки поля | HTML явно называет разметку условной. | ROM-confirmed boundaries и ворота для всех режимов. | `positions.py:395` | unknown |
| `U_EVENT_ACCURACY` | Точность personal events | Код описывает события как оценку по истории/proximity; часть фаз зависит от game flags. | Воспроизводимая точность для каждого события/сценария. | `goal4.py:3419` | unknown |
| `U_CONTROLLER_CLASSIFICATION` | Точность «человек/бот/неизвестно» | Классификация выводится из pad presence и факта инициализации pad map. | Полная семантика контроллеров во всех netplay/демо/переключениях. | `goal4.py:5118`, `goal4.py:1223` | unknown |
| `U_DEPLOYMENT` | Топология вне inspected local path | HTTP bind loopback, файлы локальные, main dispatch изучен. | Иные deployment/runtime топологии и внешние сервисы. | `tracker_web.py:423`, `goal4.py:5836` | unknown |

## Границы интерпретации

- `СостояниеМатча` — источник истины для текущей производной матчевой модели; `TrackerWeb` — источник опубликованных snapshots, но не замена raw memory или match state.
- `MiniBattleStore` владеет агрегатами серии и их persistence; `АрхивМатчей` владеет независимым плоским архивом финальных матчей.
- `frontend/app.js:534` содержит UI-only showcase data. Эти данные не доказывают существование backend event/simulation path.
- Точные координаты и estimated camera path — разные уровни достоверности пространственных данных; они не должны объединяться в одно утверждение о точности.
