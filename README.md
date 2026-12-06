# Goal 4 Tracker

Локальный Windows-трекер матчей по ROM-хеку **Goal 3 NST [T358].nes**: счёт, события, владение, игроки, мяч, погода, netplay, минибатлы, архив и повторы.

Актуально на **27 ноября 2026 года**. Версия программы — **1.1**, схема итогового отчёта — **2** (`goal4.py:87-89`, `goal4.py:3105-3426`).

## Совместимость и минимальные требования

- Windows x64.
- Mednafen **0.9.48.C0_doom** и ROM `rom/Goal 3 NST [T358].nes`; пути по умолчанию заданы в `run_tracker.py:81-87`.
- Для EXE отдельный Python не нужен.
- Для запуска из исходников — Python **3.10+** и `pymem` (`run_tracker.py:39`). В проектной `.venv` сейчас Python **3.15.2**.
- Tkinter нужен для `--desktop`; Microsoft Edge используется для отдельного stream-окна, а при его отсутствии интерфейс открывается в обычном браузере.
- Pillow нужен только для дополнительной PNG-теплокарты `--heatmap` (`goal4.py:4377`). В проверенных поставленных EXE он не включён; для PNG нужен запуск из исходников с Pillow или пересборка.
- Точные координаты доступны только при поддержанной сборке Mednafen и успешной проверке WRAM; это не универсальная совместимость с любым Mednafen.

В проверенном рабочем дереве на 27 ноября 2026 года не обнаружены `Mednafen 0.9.48.C0_doom/mednafen.exe`, `rom/Goal 3 NST [T358].nes` и ожидаемые реальные `.mc0`/`.sav`. Это ограничение окружения: live-запуск и зависящие от них тесты требуют этих файлов, а offline-разбор сохранённых дельт — нет.

## Быстрый запуск

### Готовый EXE

1. Запустите Mednafen с поддерживаемой ROM.
2. Запустите `Goal4TrackerDesktop.exe` в корне проекта или дважды щёлкните `Стрим.cmd` для stream-режима.

```bat
Goal4TrackerDesktop.exe
Goal4TrackerDesktop.exe --stream
```

Desktop-entrypoint сам добавляет `--desktop`, если не указан `--stream` (`desktop_entry.py:8-12`).

### Из `.venv`

```bat
.\.venv\Scripts\python.exe goal4.py --desktop
```

Консольный live-режим с подключением к уже запущенному процессу:

```bat
.\.venv\Scripts\python.exe goal4.py --no-html --no-wait
```

Если процессов Mednafen несколько, укажите PID:

```bat
.\.venv\Scripts\python.exe goal4.py --desktop --pid 12345
```

Полный список ключей — в [CLI_REFERENCE.md](docs/CLI_REFERENCE.md).

## Основные возможности

- Живой счёт BCD, голы, авторы, ассисты и автоголы; серии пенальти.
- Владение, успешные пасы, отборы, перехваты, подборы, удары, сейвы и рейтинги игроков.
- Точные XYZ 12 игроков и мяча из WRAM, онлайн-карта, теплокарты и пространственная аналитика.
- Стадион, поверхность, влажность, погода, ветер, фазы матча; экспериментальный HP.
- Динамическая карта PAD из WRAM `$1800..$180B`, калибровка и ники netplay.
- Desktop-панель, локальная web-панель, stream/OBS-сцена и автономный showcase.
- Минибатлы с банами команд, ротацией сторон, перерывами и восстановлением серии.
- Постоянный архив матчей, телеметрия JSONL v2, offline-прогон дельт и standalone HTML-replay без сервера и CDN.

## Результаты работы

По умолчанию результаты пишутся в `export/`:

- `match_report.json`, `match_report.html`, `match_log.txt` — итоги матча;
- `match_replay.html` — автономный повтор последнего финализированного live/offline-прогона;
- `match_deltas.jsonl` — сырьё для `--deltas`, если включён `--record`;
- `positions_live.html`, `positions_state.json`, `live.html`, `live_state.json` — live-интерфейс;
- `matches/` — постоянный legacy-архив;
- `minibattles/` — отдельное хранилище серий минибатла.

Подробности каталогов и форматов — в [DATA_FORMATS.md](docs/DATA_FORMATS.md).

## Документация

| Раздел | Для чего нужен |
|---|---|
| [USER_GUIDE.md](docs/USER_GUIDE.md) | Запуск, desktop/web/stream/OBS, минибатлы, архив и replay |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Границы системы, модули, потоки данных и схемы |
| [MEMORY_MAP.md](docs/MEMORY_MAP.md) | RAM/WRAM, кодировки, точные адреса и эвристики |
| [DATA_FORMATS.md](docs/DATA_FORMATS.md) | JSON/JSONL, export, архив, минибатлы и replay |
| [CLI_REFERENCE.md](docs/CLI_REFERENCE.md) | Режимы, ключи и значения по умолчанию |
| [BUILD_AND_TEST.md](docs/BUILD_AND_TEST.md) | Окружение, сборка EXE, тесты и fixtures |
| [DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md) | Карта репозитория, ответственность модулей и практический цикл разработки |
| [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Диагностика подключения, WRAM, браузера, OBS и хранилища |
| [STREAM.md](docs/STREAM.md) | Рамка стрима, прозрачность, fullscreen и геометрия OBS |
| [FRONTEND_USER_GUIDE.md](docs/FRONTEND_USER_GUIDE.md) | Сценарии веб-панели и восстановление серии |
| [PASS_STATISTICS.md](docs/PASS_STATISTICS.md) | Правила передач и границы достоверности статистики |

Канонический технический обзор — [PROJECT_GUIDE.md](PROJECT_GUIDE.md). Проверенная текущая сводка — [STATUS.md](STATUS.md). Исторические материалы не заменяют актуальные справочники.

## Важные ограничения

- `--rebuild-archive` сейчас заявлен, но вызывает отсутствующий метод `АрхивМатчей.восстановить_индекс()` (`goal4.py:5842-5845`); не используйте его как рабочую команду.
- Stream/OBS не включает fullscreen автоматически: кнопка «На весь экран» срабатывает только по нажатию (`frontend/app.js:15-25`).
- При создании новой серии минибатла ручные ники и названия сторон сбрасываются (`minibattle.py:85-106`).
- У DOM-прямоугольника чата и прозрачной маски OBS разные размеры; актуальные координаты приведены в [STREAM.md](docs/STREAM.md).
- Точность событий не равна телевизионной разметке: часть метрик основана на подтверждённых игровых полях и временных эвристиках. Границы достоверности разобраны в [PROJECT_GUIDE.md](PROJECT_GUIDE.md) и [PASS_STATISTICS.md](docs/PASS_STATISTICS.md).
