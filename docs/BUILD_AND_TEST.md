# Сборка и тестирование Goal 4 Tracker

Документ описывает окружение Windows x64, текущую `.venv`, сборку EXE и реальные зависимости тестов. Сборка и тесты запускаются из корня проекта; перед ними подготовьте fixtures и отдельный каталог результатов.

## 1. Платформа и окружение

- Целевая платформа — **Windows x64**.
- Заявленная совместимость — **Python 3.10+** ([run_tracker.py:39](../run_tracker.py#L39)).
- Текущее рабочее окружение — `.venv\Scripts\python.exe`, Python **3.15.2** ([.venv/pyvenv.cfg:1-5](../.venv/pyvenv.cfg#L1)).
- Git-репозиторий в рабочем каталоге не инициализирован; в корне лежит `.gitignore`, исключающий окружение, рабочие данные и артефакты (см. §10). Для сборки и тестов Git не требуется.
- Канонических `requirements*.txt`, `pyproject.toml`, `setup.py`, `setup.cfg`, `Pipfile` или `poetry.lock` нет. Зависимости устанавливаются вручную, а версии ниже — наблюдение текущей `.venv`, не lock-файл.

Проверка версии безопасна и не запускает программу:

```bat
.venv\Scripts\python.exe --version
.venv\Scripts\python.exe -m pytest --version
```

На 27 ноября 2026 года подтверждено: Python 3.15.2, pytest 9.2.0.

## 2. Зависимости

| Компонент | Обязательность | Где нужен | Состояние/примечание |
|---|---|---|---|
| `pymem` | Обязателен | Импорт и live-подключение к Mednafen | В текущей `.venv`: 1.14.0. Нужен даже для `goal4.py --help`, потому что импорт происходит до парсера. |
| Tkinter | Опционален для web/console, обязателен для desktop | `--desktop`, `--settings`, Desktop EXE | Обычно входит в Python; в нестандартной сборке может отсутствовать. |
| Microsoft Edge | Опционален | Stream app-window | При отсутствии stream открывается в обычном браузере. |
| Playwright + Google Chrome | Только browser-тесты | `test_live_map_browser.py`, `test_stream_browser.py` | Playwright 1.65.0 установлен. Fixture запускает `channel="chrome"`; одного Chromium из Playwright может быть недостаточно. |
| Pillow | Опционален | PNG `--heatmap` | В текущей `.venv` не установлен; в проверенных EXE модулей Pillow нет. Без него PNG пропускаются. |
| PyInstaller | Только сборка | `build_goal4_exe.py` и исторические сборщики | В текущей `.venv`: 6.22.3. |
| pytest | Только тесты | Запуск `test_*.py` | В текущей `.venv`: 9.2.0. |
| Node.js | Опционален | Одна проверка JS syntax | Если `node` отсутствует, тест пропускается. |
| Mednafen 0.9.48.C0_doom + ROM | Live runtime | Подключение, scan, live | Не Python-пакет. Пути по умолчанию относительно `<root>`. |
| Реальные `.mc0`/`.sav` | Только отдельные тесты | WRAM/positions/browser | Не нужны для синтетических core-тестов. |

В снимке рабочего дерева на 27 ноября 2026 года `Mednafen 0.9.48.C0_doom/mednafen.exe`, `rom/Goal 3 NST [T358].nes` и ожидаемые `.mc0`/`.sav` отсутствуют. Поэтому live-проверка сейчас недоступна, а тесты, которым нужны реальные файлы Mednafen, требуют отдельной подготовки окружения.

### 2.1. Создание `.venv` с нуля

Проектная `.venv` в Git не хранится, поэтому после клонирования её нужно создать и заполнить:

```bat
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install pymem pytest playwright pyinstaller
```

Подойдёт любой Python 3.10+ с Tcl/Tk для desktop-режима. Pillow ставится отдельно и только для PNG-теплокарт. Без `pymem` не запустится даже `goal4.py --help`.

### 2.2. Установка в существующую `.venv`

Так как manifest-файлов нет, команды ниже являются справочными; перед установкой сверьте нужные пакеты с текущим окружением.

```bat
.venv\Scripts\python.exe -m pip install pymem
.venv\Scripts\python.exe -m pip install pytest playwright pyinstaller
.venv\Scripts\python.exe -m pip install Pillow
```

Для browser-тестов также установите системный Google Chrome. Playwright управляет своим driver, но fixture явно запрашивает канал `chrome` ([test_live_map_browser.py:17-22](../test_live_map_browser.py#L17)). Команда `playwright install chromium` сама по себе не гарантирует наличие Google Chrome channel.

Tkinter обычно нельзя добавить через `pip` в уже установленный Python. Проверка:

```bat
.venv\Scripts\python.exe -c "import tkinter; print(tkinter.TkVersion)"
```

Если импорт не удаётся, нужна сборка Python с Tcl/Tk либо другой интерпретатор. Edge и Chrome являются системными приложениями.

### 2.3. Безопасные preflight-проверки

Эти команды не запускают live-сбор, эмулятор или браузер:

```bat
.venv\Scripts\python.exe goal4.py --help
.venv\Scripts\python.exe goal4.py --version
.venv\Scripts\python.exe -m pytest --version
.venv\Scripts\python.exe -c "import pymem, tkinter; print('runtime imports ok')"
```

Последняя команда требует и `pymem`, и Tkinter. Для web-only окружения проверяйте их раздельно. `goal4.py --help` уже требует `pymem` ([run_tracker.py:65-68](../run_tracker.py#L65)).

## 3. Сборка основных EXE

Рекомендуемый сборщик — [build_goal4_exe.py](../build_goal4_exe.py). Он вызывает PyInstaller с `--onefile`, `--clean`, `--noconfirm`, собирает подмодули `pymem` и добавляет скрытые импорты ([build_goal4_exe.py:21-36](../build_goal4_exe.py#L21)).

### 3.1. Консольный `Goal4Tracker.exe`

```bat
.venv\Scripts\python.exe build_goal4_exe.py
```

Результат:

```text
dist\Goal4Tracker.exe
```

Это однофайловая консольная сборка с entry point `goal4_exe.py`. Она поддерживает все текущие флаги `goal4.py`; `goal4_exe.py` отвечает за UTF-8, диагностический лог и обработку исключений ([goal4_exe.py:16-83](../goal4_exe.py#L16)).

### 3.2. Настольный `Goal4TrackerDesktop.exe`

```bat
.venv\Scripts\python.exe build_goal4_exe.py --desktop
```

Результат:

```text
Goal4TrackerDesktop.exe
```

EXE создаётся в корне проекта, используется `--windowed`, entry point `desktop_entry.py`, а spec-файл помещается в `build/` ([build_goal4_exe.py:39-58](../build_goal4_exe.py#L39)). Desktop entry автоматически добавляет `--quiet-console`, а без `--stream` ещё и `--desktop` ([desktop_entry.py:8-16](../desktop_entry.py#L8)).

Сборщик принимает только пустой список аргументов или ровно `--desktop`. Рабочего `--help` нет: любой другой аргумент приводит к сообщению `Запуск: python build_goal4_exe.py [--desktop]`.

### 3.3. Что встраивается

В обе основные сборки включаются:

- `frontend/` — web-интерфейс и stream-панель;
- `pads.json` — fallback-соответствие слотов и падов; подтверждённая WRAM-карта имеет приоритет;
- `teams.json` — названия команд;
- скрытые импорты `field_detector`, `netplay_players`, `positions`, `match_archive` и `pymem.process`.

При поиске конфигов внешний файл рядом с EXE имеет приоритет над встроенным; затем проверяется текущий рабочий каталог ([goal4.py:301-331](../goal4.py#L301), [goal4.py:435-466](../goal4.py#L435)). Поэтому пользователь может положить свой `teams.json`/`pads.json` рядом с EXE без пересборки.

### 3.4. Важно: корень frozen EXE

Для собранного EXE `<root>` — каталог самого EXE, а не временная папка PyInstaller ([goal4.py:69-75](../goal4.py#L69), [run_tracker.py:75-87](../run_tracker.py#L75)). Следствия:

- `Goal4TrackerDesktop.exe` в корне проекта по умолчанию видит `Mednafen 0.9.48.C0_doom/`, `rom/` и `export/` в корне проекта.
- `dist\Goal4Tracker.exe` по умолчанию ищет те же ресурсы относительно `dist/`.
- Если консольный EXE оставлен в `dist/`, а Mednafen/ROM находятся в корне, запускайте его с явными `--emu`, `--rom` и `--export` либо скопируйте EXE в корень проекта.
- созданные frozen-лаунчером `tracker.log` и `crash.log` находятся в `<каталог EXE>/export/`, а не обязательно в каталоге из `--export`. Для windowed Desktop EXE `tracker.log` создаётся при отсутствии stdout/stderr, если доступна запись; обычный консольный EXE создаёт его только при отсутствии stdout/stderr или `--quiet-console` ([goal4_exe.py:16-31](../goal4_exe.py#L16), [goal4_exe.py:50-83](../goal4_exe.py#L50)).

### 3.5. Проверка после сборки

После реальной сборки безопасны проверки наличия файла и справки:

```bat
dir dist\Goal4Tracker.exe
dist\Goal4Tracker.exe --version
dist\Goal4Tracker.exe --help
```

Для Desktop EXE `--help` не подключается к игре, но windowed-лаунчер при отсутствии stdout/stderr может создать добавочный `export/tracker.log` рядом с EXE. Это не строго read-only операция. Проверка интерфейса, dashboard, stream и live-подключения требует отдельного запуска и не входит в read-only проверку.

## 4. Исторические варианты сборки

Они сохранены для совместимости и не являются рекомендуемым путём для текущего Goal 4 Tracker.

| Вариант | Сборщик и результат | Особенности |
|---|---|---|
| HP | `build_goal4_hp_exe.py` → `dist\Goal4TrackerHP.exe` | Console onefile; entry point всегда добавляет `--hp`; PoC-блок HP ([build_goal4_hp_exe.py:21-41](../build_goal4_hp_exe.py#L21), [goal4_hp_exe.py:37-41](../goal4_hp_exe.py#L37)). |
| Map | `build_goal4_map_exe.py` → `dist\Goal4TrackerMap.exe` | Исторический промежуточный вариант. Отказывается перезаписывать существующий EXE и возвращает `1` ([build_goal4_map_exe.py:18-21](../build_goal4_map_exe.py#L18)). В текущем `dist/` файл уже присутствует. |
| FieldMonitor | `build_exe.py` → `dist\FieldMonitor.exe` | Отдельный monitor поля/погоды/ветра через `track_field.py`, не основной matcher ([build_exe.py:20-37](../build_exe.py#L20), [field_monitor_exe.py:31-36](../field_monitor_exe.py#L31)). |

Также существуют `Goal4Tracker.spec`, `Goal4TrackerHP.spec`, `FieldMonitor.spec` и сгенерированный `build/Goal4TrackerDesktop.spec`, но основной воспроизводимый путь — `build_goal4_exe.py`. `build_map.py` не собирает `Goal4TrackerMap.exe`, а генерирует старый HTML map replay.

## 5. Карта тестов

В корне проекта 17 файлов `test_*.py`. Они не требуют живого Mednafen, кроме случаев, где явно указано чтение реальных файлов; browser-тесты запускают headless Chrome. Запускать их следует из корня проекта, чтобы импорты и относительные fixture-пути работали.

### 5.1. Ядро и модель — синтетические RAM/WRAM

- `test_core_bugs.py`
- `test_dynamic_pad_touch.py`
- `test_goal_contacts.py`
- `test_saves_live.py`
- `test_spatial_territory.py`
- `test_shootout_roster.py`
- `test_console_dashboard.py`
- `test_broadcast_names.py`
- `test_minibattle.py`

Эти тесты в основном используют синтетические кадры и `tmp_path`. `test_goal_contacts.py` и `test_shootout_roster.py` читают JSONL из `tests/fixtures` ([test_goal_contacts.py:113-177](../test_goal_contacts.py#L113), [test_shootout_roster.py:9-13](../test_shootout_roster.py#L9)). Эмулятор и браузер им не нужны.

### 5.2. Экспорт, archive и web backend

- `test_autosave.py`
- `test_frontend_integration.py`
- `test_tracker_web.py`

Используют `tmp_path`, mock connection/monitor и loopback HTTP. `test_autosave.py` читает `export/ram_deltas_10-0.jsonl` для offline-прогона ([test_autosave.py:266-270](../test_autosave.py#L266)). `test_frontend_integration.py` содержит subprocess-проверку `pythonw.exe`; при отсутствии `pythonw.exe` тест пропускается ([test_frontend_integration.py:83-97](../test_frontend_integration.py#L83)). Живой Mednafen не требуется.

### 5.3. WRAM и реальные файлы Mednafen

- `test_wram.py` — читает настоящий `Mednafen 0.9.48.C0_doom/mednafen.exe`, проверяет MD5 `39bcb622bdfd0c67358546759b74c1f8`, но память процесса mocked; живой процесс не нужен ([test_wram.py:10-18](../test_wram.py#L10), [test_wram.py:42-67](../test_wram.py#L42)).
- `test_positions_exact.py` — один тест требует `.mc0` по пути `Mednafen 0.9.48.C0_doom/mcs/Goal 3 NST [T358].a37a0ab0ed1702f5f1ee9cc8ac22da5a.mc0` ([test_positions_exact.py:17-19](../test_positions_exact.py#L17), [test_positions_exact.py:92-103](../test_positions_exact.py#L92)); остальные в основном синтетические. Проверка JS syntax пропускается без Node ([test_positions_exact.py:235-242](../test_positions_exact.py#L235)).
- `test_live_map.py` — импортирует parser/state из `test_positions_exact.py` и создаёт mocked `ПамятьМатча` на основе того же `.mc0` ([test_live_map.py:12-42](../test_live_map.py#L12)). Реальный процесс Mednafen не нужен, но файл `.mc0` нужен.

### 5.4. Browser-тесты

- `test_live_map_browser.py` — `pytest.importorskip("playwright.sync_api")`, затем `chromium.launch(channel="chrome", headless=True)` ([test_live_map_browser.py:9-22](../test_live_map_browser.py#L9)). Требует Playwright, Google Chrome и `.mc0`; mobile-тест дополнительно читает `.sav` ([test_live_map_browser.py:147-151](../test_live_map_browser.py#L147)). Скриншоты по умолчанию идут в `tmp_path`, либо в каталог `MAP_TEST_ARTIFACTS` ([test_live_map_browser.py:185-188](../test_live_map_browser.py#L185)).
- `test_stream_browser.py` — жёстко импортирует Playwright и переиспользует browser fixture ([test_stream_browser.py:5-8](../test_stream_browser.py#L5)). Пишет скриншоты в `output/stream-review`, поэтому не является строго read-only ([test_stream_browser.py:57-59](../test_stream_browser.py#L57)). Живой Mednafen не нужен.

Отсутствие Python-пакета Playwright в `test_live_map_browser.py` даёт skip. Отсутствие Chrome при установленном Playwright приводит к ошибке fixture. `test_stream_browser.py` при отсутствии Playwright может упасть уже на импорте, а не пропуститься.

### 5.5. Fixtures

Основные JSONL fixtures:

- `tests/fixtures/goal_pad5_reported_pad1.jsonl`
- `tests/fixtures/goal_pad5_unattributed_1_0.jsonl`
- `tests/fixtures/goal_pad2_gap_1_3.jsonl`
- `tests/fixtures/goal_pad2_gap_1_3.meta.json`
- `tests/fixtures/goal_pad2_celebration_2_3.jsonl`
- `tests/fixtures/shootout_full_roster.jsonl`

Дополнительные файлы в `export/`:

- `export/ram_deltas_10-0.jsonl` — используется `test_autosave.py`;
- `export/ram_deltas_0-4.jsonl` — дополнительные offline-данные.

Реальные Mednafen-файлы:

- `Mednafen 0.9.48.C0_doom/mednafen.exe`;
- `Mednafen 0.9.48.C0_doom/mcs/Goal 3 NST [T358].a37a0ab0ed1702f5f1ee9cc8ac22da5a.mc0`;
- `Mednafen 0.9.48.C0_doom/sav/Goal 3 NST [T358].a37a0ab0ed1702f5f1ee9cc8ac22da5a.sav`.

## 6. Команды запуска тестов

Все команды этого раздела запускаются из корня проекта.

### 6.1. Безопасный smoke-набор без эмулятора и браузера

```bat
.venv\Scripts\python.exe -m pytest -q ^
  test_core_bugs.py ^
  test_dynamic_pad_touch.py ^
  test_saves_live.py ^
  test_spatial_territory.py ^
  test_console_dashboard.py ^
  test_broadcast_names.py ^
  test_minibattle.py
```

Этот набор использует синтетические данные и `tmp_path`; он не запускает Mednafen, live-сбор, сборку EXE или браузер. Тесты всё равно создают временные файлы, поэтому «безопасный» здесь означает отсутствие live-побочных эффектов, а не полную read-only работу.

### 6.2. Fixture-тесты атрибуции

```bat
.venv\Scripts\python.exe -m pytest -q test_goal_contacts.py test_shootout_roster.py
```

Нужны JSONL из `tests/fixtures`; эмулятор и браузер не нужны.

### 6.3. Экспорт/archive/web backend

```bat
.venv\Scripts\python.exe -m pytest -q test_autosave.py test_frontend_integration.py test_tracker_web.py
```

Нужны `export/ram_deltas_10-0.jsonl` и loopback HTTP. `pythonw.exe` опционален. Тесты не подключаются к живому Mednafen.

### 6.4. WRAM/positions

```bat
.venv\Scripts\python.exe -m pytest -q test_wram.py test_positions_exact.py test_live_map.py
```

Нужны настоящие Mednafen EXE и `.mc0`. Память процесса mocked; Node опционален. Без `.mc0` соответствующие тесты падают.

### 6.5. Browser

```bat
.venv\Scripts\python.exe -m pytest -q test_live_map_browser.py test_stream_browser.py
```

Нужны Playwright, Google Chrome channel, `.mc0`, а для mobile-теста ещё `.sav`. Тесты создают loopback HTTP и скриншоты. `test_stream_browser.py` пишет в `output/stream-review`.

### 6.6. Полный suite

```bat
.venv\Scripts\python.exe -m pytest -q
```

Не запускайте эту команду как read-only проверку: browser-тесты пишут скриншоты, а часть тестов зависит от реальных `.mc0`/`.sav`/Mednafen EXE. Для локального запуска сначала убедитесь, что все fixtures на месте и каталоги результатов не содержат нужных пользовательских данных.

## 7. Известный результат и его границы

Целевой прогон от 27 ноября 2026 года по core, autosave, pad/shootout/goal, minibattle, broadcast, console, positions и web дал:

```text
106 passed, 1 failed
```

Единственный сбой был вызван отсутствующим `.mc0`; это проблема окружения, а не подтверждённый дефект логики. Результат относится только к указанному целевому набору и **не является полным suite**: он не доказывает прохождение всех 17 файлов.

## 8. Изоляция результатов и запрет перезаписи

При ручной проверке live/offline всегда задавайте новый каталог:

```bat
.venv\Scripts\python.exe goal4.py --deltas "export\source\match_deltas.jsonl" --no-netplay --export "export\review_new" --out "export\review_new\report.json"
```

Для live:

```bat
.venv\Scripts\python.exe goal4.py --desktop --record --export "export\live_new_%RANDOM%_%RANDOM%"
```

Правила:

- не направляйте `--export` в каталог с архивом, отчётами или записями, которые нужно сохранить;
- `--record` открывает `<export>/match_deltas.jsonl` в режиме `w` при новом мониторе ([goal4.py:5264-5270](../goal4.py#L5264));
- live-старт удаляет stop-файл ([goal4.py:5686-5692](../goal4.py#L5686));
- `--scan` пишет глобальные `export/ram_deltas.jsonl` и `export/ram_map_candidates.json`, игнорируя выбранный `--export`, и перезаписывает первый файл ([run_tracker.py:1298-1317](../run_tracker.py#L1298));
- `--no-autosave` отключает `matches/`, но не отключает корневые отчёты, replay и `minibattles/`;
- browser-тесты создают скриншоты; для `test_live_map_browser.py` можно задать отдельный `MAP_TEST_ARTIFACTS`, а `test_stream_browser.py` использует фиксированный `output/stream-review`;
- созданные frozen EXE диагностические логи находятся рядом с EXE независимо от `--export`; консольный EXE не обязан создавать `tracker.log` при каждом запуске.

## 9. Быстрая диагностика сборки и тестов

| Симптом | Причина/действие |
|---|---|
| `goal4.py --help` завершается сообщением про `pymem` | Установите `pymem` в `.venv`; импорт обязателен даже для справки. |
| Desktop не запускается с ошибкой Tkinter | Установите Python с Tcl/Tk либо используйте web/console. |
| Stream не открывает Edge | Ожидаемый fallback в браузере; Edge не обязателен. |
| `--heatmap` не создаёт PNG | Нет Pillow. Установите его для запуска из исходников либо пересоберите EXE; в проверенных поставленных EXE Pillow отсутствует. |
| Browser-тест skip | Не установлен Python-пакет Playwright. |
| Browser-тест падает при launch | Нет Google Chrome channel или проблема с Playwright driver. |
| Падает real coordinates test | Нет `.mc0` по ожидаемому пути. |
| `build_goal4_exe.py --help` выдаёт ошибку | У сборщика нет `--help`; допустимы только пустой запуск и `--desktop`. |
| `--rebuild-archive` даёт `AttributeError` | Известный текущий дефект: вызывается отсутствующий метод; не используйте флаг на рабочих архивах. |

## 10. Git, `.gitignore` и чистое рабочее дерево

В корне лежит `.gitignore`. В репозиторий не попадают:

| Исключено | Почему | Как восстановить |
|---|---|---|
| `.venv/`, `__pycache__/`, `.pytest_cache/`, `*.pyc` | Локальное окружение и кеши | Создать `.venv` по §2.1 |
| `export/` | Рабочие данные программы: отчёты, телеметрия, `matches/`, `minibattles/`, профиль `stream-browser/` | Создаются программой при запуске |
| `build/`, `dist/`, `output/` | Артефакты PyInstaller и тестов | Пересобираются сборщиками и тестами |
| `*.log`, `tracker.lock` | Диагностические логи и lock-файл | Создаются при запуске |

Готовые EXE в корне (`Goal4TrackerDesktop.exe`, `FieldMonitor.exe`) намеренно не игнорируются — это актуальный билд.

Что нужно знать после клонирования без `export/`:

- `test_autosave.py` читает `export/ram_deltas_10-0.jsonl`; без файла тест не пройдёт ([test_autosave.py:266-270](../test_autosave.py#L266)).
- `tools/audit_saves.py` и `tools/audit_live_contacts.py` по умолчанию читают `export/live_validation_31570_25635/match_deltas.jsonl`.
- `export/ram_deltas_0-4.jsonl` — дополнительные offline-данные; `export/ram_deltas.jsonl` перезаписывает `--scan` ([run_tracker.py:1298-1317](../run_tracker.py#L1298)).

Эти файлы при необходимости переносятся отдельно и не должны попадать в коммиты.
