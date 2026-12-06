# Справочник CLI Goal 4 Tracker

Документ описывает фактическое поведение текущего кода, а не только подсказки `argparse`. Основная точка входа — `goal4.py`, версия программы — **Goal 4 Tracker 1.1** ([goal4.py:87-89](../goal4.py#L87)). Парсер находится в [goal4.py:5567-5683](../goal4.py#L5567).

## 1. Безопасная проверка справки

Из корня проекта в Windows:

```bat
.venv\Scripts\python.exe goal4.py --help
.venv\Scripts\python.exe goal4.py --version
```

`--help` не подключается к эмулятору, но для импорта `goal4.py` уже нужен `pymem`: `run_tracker.py` импортирует его до разбора аргументов ([run_tracker.py:65-68](../run_tracker.py#L65)). Без ключей запускается не справка, а живой режим ожидания Mednafen.

## 2. Выбор режима и приоритеты

Флаги режимов **не объявлены mutually exclusive**. Главная функция обрабатывает их в таком порядке ([goal4.py:5836-5851](../goal4.py#L5836)):

1. `--settings` включает `--desktop` и `--quiet-console`.
2. `--rebuild-archive` заявлен как восстановление индекса архива, но в текущем коде завершается ошибкой отсутствующего метода (см. раздел 8).
3. `--netplay` выполняет один опрос netplay и завершает работу.
4. `--deltas PATH` запускает offline-прогон записи.
5. Во всех остальных случаях вызывается живой режим.

Внутри живого режима `--scan` выполняется после подключения к Mednafen; `--no-html` и `--scan` обходят создание `TrackerWeb` ([goal4.py:5737-5744](../goal4.py#L5737), [goal4.py:5799-5803](../goal4.py#L5799)). `--desktop` проверяется раньше `--stream`, поэтому при одновременном указании этих двух флагов открывается настольный дашборд, а автоматическое stream-окно не создаётся ([goal4.py:5813-5824](../goal4.py#L5813)).

Важные сочетания:

- `--dashboard --no-html` **не** даёт offline-дашборд: `--no-html` вызывает живой сбор и подключение к игре.
- `--console` не выбирает консольный интерфейс. Для консольного live-пути используйте `--no-html`, при необходимости `--plain`.
- `--settings` — не отдельная ветка интерфейса, а сочетание desktop + quiet console.
- `--record` — модификатор live-режима; `--heatmap`, `--pads-map`, `--no-autosave` и параметры вывода применяются в live/offline.

## 3. Все аргументы `goal4.py`

Для булевых флагов значение по умолчанию — `false`, если не указано иное. Пути можно заключать в кавычки.

### 3.1. Общие и режимы

| Аргумент | Значение | Фактическое назначение |
|---|---|---|
| `-h`, `--help` | — | Справка argparse без подключения к игре. |
| `--version` | — | `Goal 4 Tracker 1.1`. |
| `--desktop` | false | Настольный Tkinter-дашборд; web backend остаётся. |
| `--settings` | false | Включает `--desktop --quiet-console`. |
| `--dashboard` | false | Интерфейс минибатла без сбора данных из игры; сервер и хранилище создаются. |
| `--stream` | false | Рамка стрима в отдельном окне Edge; при недоступности Edge — браузер с `?view=stream`. |
| `--console` | false | Только парсится. Не переключает UI; в frozen-лаунчере служит исключением из скрытия консоли. |
| `--quiet-console` | false | Скрывает собственную консоль frozen EXE только при запуске одним процессом; не влияет на терминал пользователя. |
| `--rebuild-archive` | false | **Текущий дефект:** вызывается отсутствующий метод, см. раздел 8. |
| `--deltas PATH` | `None` | Offline-прогон JSONL RAM/WRAM; эмулятор не нужен. |
| `--netplay` | false | Одноразовый снимок состава netplay. |
| `--scan` | false | Разведка ОЗУ через legacy `РазведчикОЗУ`. |

Источник: [goal4.py:5575-5589](../goal4.py#L5575), [goal4_exe.py:50-65](../goal4_exe.py#L50).

### 3.2. Подключение

| Аргумент | По умолчанию | Значение |
|---|---|---|
| `--pid INT` | `None` | PID `mednafen.exe`; если задан, подключение выполняется без ожидания. |
| `--no-wait` | false | Цепляться к уже работающему процессу, не ждать запуска. |
| `--wait-timeout FLOAT` | `1800.0` | Ожидание появления процесса, секунды. |
| `--emu PATH` | `<root>/Mednafen 0.9.48.C0_doom` | Папка эмулятора. |
| `--rom PATH` | `<root>/rom/Goal 3 NST [T358].nes` | ROM. |
| `--timeout FLOAT` | `60.0` | Таймаут поиска ОЗУ, секунды; это не `--wait-timeout`. |

`<root>` — каталог `goal4.py` при запуске из исходников либо каталог EXE при frozen-запуске ([goal4.py:69-75](../goal4.py#L69), [run_tracker.py:75-87](../run_tracker.py#L75)). Поэтому консольный EXE из `dist/` по умолчанию ищет эмулятор и ROM относительно `dist/`; если они находятся в корне проекта, задайте `--emu` и `--rom` явно.

### 3.3. Сбор и запись

| Аргумент | По умолчанию | Значение |
|---|---|---|
| `--seconds FLOAT` | `0` | Live: до Ctrl+C/stop-файла/завершения процесса; dashboard: ограничивает время работы интерфейса. Scan: 300 секунд при `0`. Offline `--deltas`: не ограничивает прогон. |
| `--rate FLOAT` | `30.0` | Частота опроса RAM, Гц. |
| `--refresh FLOAT` | `0.5` | Период обновления дашборда/live-вывода, секунды; при web отрисовка выполняется не чаще `max(2.0, --refresh)` ([goal4.py:5376-5379](../goal4.py#L5376)). |
| `--checkpoint-seconds FLOAT` | `30` | Период `current_match.json`; `0` отключает checkpoint. |
| `--pitch-file PATH` | `None` | JSON с границами поля и ворот. |
| `--record` | false | Запись RAM/WRAM в `<export>/match_deltas.jsonl`. |
| `--stop-file PATH` | `<root>/export/stop.txt` | Появление файла мягко останавливает live/scan. Неизменённый default переносится в `<export>/stop.txt`. |
| `--speed FLOAT` | `0` | Только `--deltas`: `0` — без пауз, `>0` — воспроизведение по меткам времени с делением скорости. |
| `--netplay-interval FLOAT` | `5.0` | Период опроса netplay в live-режиме, секунды. |

Переназначение default stop-файла и JSON-отчёта выполняется после `parse_args` ([goal4.py:5677-5683](../goal4.py#L5677)). Явно заданный `--stop-file` не переносится.

### 3.4. Вывод, стороны и конфигурация

| Аргумент | По умолчанию | Значение |
|---|---|---|
| `--export PATH` | `<root>/export` | Основной каталог результатов. |
| `--out PATH` | `None` → `<export>/match_report.json` | Путь JSON-отчёта. В `--netplay` JSON пишется только если `--out` задан явно. |
| `--no-html` | false | Не создаёт live HTML и не запускает live map server. Итоговые HTML/replay всё равно сохраняются. |
| `--no-browser` | false | В web-режиме не открывает браузер автоматически; HTTP-адрес остаётся в консоли. На `--desktop` не влияет: desktop-ветка возвращается раньше проверки этого флага. |
| `--no-netplay` | false | Не опрашивать netplay. |
| `--side1 {право,лево}` | `None` | Начальная сторона атаки команды 1; фактический default — `право`. |
| `--no-swap-sides` | false | Отключить автоматический переворот сторон в перерыве. |
| `--swap-file PATH` | `None` → `<export>/swap_sides.txt` | Ручной файл-триггер смены сторон. |
| `--pads-map` | false | Режим калибровки падов; сохраняет `pads_observed.json`. |
| `--hp` | false | PoC-блок HP игроков `$04E4`. |
| `--heatmap` | false | Запрашивает дополнительные PNG-теплокарты; нужен Pillow. В проверенных поставленных EXE Pillow не включён, поэтому PNG молча пропускаются. |
| `--no-autosave` | false | Отключить постоянный архив `<export>/matches/`. |
| `--plain` | false | Построчный консольный вывод без перерисовки экрана. |
| `--teams-scan` | false | Печатать номер команды при выборе. |
| `--teams-file PATH` | `None` | Файл названий команд; default — поиск `teams.json`. |
| `--pads-file PATH` | `None` | Fallback-файл соответствия слотов и падов; default — поиск `pads.json`. Подтверждённая WRAM-карта имеет приоритет. |
| `--pads STRING` | `None` | Два fallback-списка через `/`, например `"1,3,5,7,9,11/2,4,6,8,10,12"`. |
| `--team1 STRING` | `"Команда 1"` | Явное имя команды 1; заглушка позволяет взять имя из RAM/`teams.json`. |
| `--team2 STRING` | `"Команда 2"` | Явное имя команды 2. |
| `--ball-debug` | false | Диагностика изменений мяча `$0492/$050D/$0525`. |
| `--weather-debug` | false | Диагностика анимаций игроков во время молнии/смерча. |

Источник: [goal4.py:5622-5675](../goal4.py#L5622).

### 3.5. Пады, команды и стороны

- Пады по умолчанию: команда 1 — `[1, 7, 3, 5, 9, 11]`, команда 2 — `[2, 4, 6, 8, 12, 10]` ([goal4.py:265-273](../goal4.py#L265)).
- Подтверждённая динамическая карта из WRAM `$1800..$180B` имеет приоритет. `pads.json` и `--pads` используются только как fallback; после определения вратаря fallback принудительно назначает PAD 3/4 ([goal4.py:475-493](../goal4.py#L475), [goal4.py:1273-1284](../goal4.py#L1273)).
- `teams.json` и `pads.json` ищутся в `<root>`, затем в текущем рабочем каталоге, затем во встроенных ресурсах EXE. Внешний файл имеет приоритет над встроенным ([goal4.py:301-331](../goal4.py#L301), [goal4.py:435-466](../goal4.py#L435)).
- `--pads` применяется после загрузки файла и переопределяет таблицу ([goal4.py:5746-5749](../goal4.py#L5746)).
- По умолчанию команда 1 атакует вправо, команда 2 влево. В перерыве стороны автоматически меняются; `--no-swap-sides` отключает это правило ([goal4.py:927-939](../goal4.py#L927)).
- `--side1` задаёт и подтверждает начальную сторону. `--swap-file` создаётся пользователем для ручной смены; после срабатывания файл удаляется ([goal4.py:1823-1834](../goal4.py#L1823)).

## 4. Режимы работы

### 4.1. Web/live по умолчанию

```bat
.venv\Scripts\python.exe goal4.py --export "export\session_001"
```

Без `--no-html` создаётся `TrackerWeb`, сразу публикуется страница точной карты и запускается HTTP-сервер на `127.0.0.1`. Обычный web использует свободный порт; desktop/stream сначала пробуют `8765`, а при занятости переходят на свободный ([goal4.py:5799-5812](../goal4.py#L5799), [tracker_web.py:422-432](../tracker_web.py#L422)). Сервер проверяет `Host` и не предназначен для публикации во внешнюю сеть.

`--no-browser` только отменяет автоматическое открытие окна. `--no-html` отключает live web/map server, но сохранение итогового отчёта остаётся.

### 4.2. Консольный live

```bat
.venv\Scripts\python.exe goal4.py --no-html --plain --record --export "export\console_001"
```

`--no-html` выбирает прямой live-сбор. `--plain` включает построчный вывод; без него программа пытается перерисовывать консоль и автоматически переходит к построчному режиму, если перерисовка недоступна ([goal4.py:5276-5287](../goal4.py#L5276)). `--console` для этого не требуется.

### 4.3. Desktop и settings

```bat
.venv\Scripts\python.exe goal4.py --desktop --export "export\desktop_001"
.venv\Scripts\python.exe goal4.py --settings
```

Desktop запускает Tkinter-дашборд и использует тот же web backend. `--settings` фактически добавляет `--desktop --quiet-console`; отдельной логики выбора только окна настроек в `goal4.py` нет.

### 4.4. Stream

```bat
.venv\Scripts\python.exe goal4.py --stream --export "export\stream_001"
```

Программа пытается открыть Edge app-window. Если Edge не найден, открывается обычный браузер с `?view=stream` ([goal4.py:5816-5824](../goal4.py#L5816)). `Ctrl+Shift+F10` скрывает/возвращает рамку стрима. Edge — опциональная системная зависимость; browser fallback не требует Edge.

### 4.5. Dashboard без игры

```bat
.venv\Scripts\python.exe goal4.py --dashboard --export "export\dashboard_001"
```

`TrackerWeb` и `MiniBattleStore` создаются, но `_живой_сбор` пропускается ([goal4.py:5784-5796](../goal4.py#L5784)). Это интерфейс существующих минибатлов, а не offline-режим для произвольного JSONL. Не сочетайте с `--no-html`, если цель — именно dashboard без подключения.

### 4.6. Offline `--deltas`

```bat
.venv\Scripts\python.exe goal4.py --deltas "export\session_001\match_deltas.jsonl" --no-netplay --speed 0 --export "export\replay_001" --out "export\replay_001\report.json"
```

Эмулятор не запускается. Декодер принимает формат v1 и текущий v2 RAM/WRAM ([telemetry.py:8-52](../telemetry.py#L8)). Если не указан `--no-netplay`, состав netplay опрашивается один раз. `--seconds` на длительность offline-прогона не влияет. По завершении сохраняются итоговые отчёты и, если не указан `--no-autosave`, архив матчей ([goal4.py:5429-5520](../goal4.py#L5429)).

### 4.7. Только netplay

```bat
.venv\Scripts\python.exe goal4.py --netplay --out "export\netplay_snapshot.json"
```

Выполняется один снимок. JSON создаётся **только** при явно заданном `--out`; иначе результат печатается в консоль. Без Mednafen и подтверждённых серверов обычно выводится диагностика и возвращается `0`; исключение при опросе возвращает `1` ([goal4.py:5527-5560](../goal4.py#L5527)).

### 4.8. Scan

```bat
.venv\Scripts\python.exe goal4.py --scan --seconds 300 --rate 30 --export "export\scan_001"
```

Scan подключается к Mednafen, собирает полные снимки всех 8192 байт и ищет кандидатов адресов. При `--seconds 0` используется 300 секунд; частота равна `max(1, int(--rate / 3))` ([goal4.py:5737-5744](../goal4.py#L5737)).

**Ограничение изоляции:** legacy scanner пишет `<root>/export/ram_deltas.jsonl` и `<root>/export/ram_map_candidates.json`, а не в выбранный `--export` ([run_tracker.py:91-95](../run_tracker.py#L91), [run_tracker.py:1298-1317](../run_tracker.py#L1298)). `ram_deltas.jsonl` открывается в режиме `w` и перезаписывается. Не запускайте scan в каталоге с нужными пользовательскими результатами.

### 4.9. Record

`--record` пишет `<export>/match_deltas.jsonl`. Новый монитор открывает файл в режиме `w`; reconnect с уже установленным `_record_started` дописывает в режиме `a` ([goal4.py:5264-5270](../goal4.py#L5264)). Поэтому повторный запуск с тем же `--export` может уничтожить предыдущую запись.

Текущий telemetry format v2 содержит RAM и WRAM, полный снимок первого кадра и затем примерно каждые 10 секунд. Если WRAM недоступна, поле `wram` может быть `null` ([telemetry.py:55-76](../telemetry.py#L55)).

### 4.10. Автоматический архив

Постоянный архив включается по умолчанию и хранится в `<export>/matches/`: `session.json`, `index.html` и отдельная папка на матч с JSON/HTML/log ([match_archive.py:295-316](../match_archive.py#L295), [match_archive.py:343-410](../match_archive.py#L343)). Запись с тем же UID обновляется, а имена папок делаются уникальными.

`--no-autosave` отключает только этот архив. Корневые `match_report.*`, `match_log.txt`, replay и web-хранилище `<export>/minibattles/` продолжают создаваться ([goal4.py:5065-5069](../goal4.py#L5065), [minibattle.py:42-46](../minibattle.py#L42)).

## 5. Выходные файлы

| Файл | Когда создаётся | Путь |
|---|---|---|
| `match_report.json` | При финализации live/offline-прогона | `--out`, default `<export>/match_report.json` |
| `match_report.html` | При финализации live/offline-прогона | `<export>/match_report.html` |
| `match_log.txt` | При финализации live/offline-прогона | `<export>/match_log.txt` |
| `match_replay.html` | При финализации live/offline-прогона; не при каждом автосохранении матча | `<export>/match_replay.html` |
| `positions_live.html` | Web/live карта | `<export>/positions_live.html` |
| `positions_state.json` | Web/live карта | `<export>/positions_state.json` |
| `live_state.json` | Live без `TrackerWeb`, включая `--no-html` | `<export>/` |
| `live.html` | Legacy live-страница прямого монитора; основной web и `--no-html` пути её не создают | `<export>/` |
| `current_match.json` | Checkpoint, если период больше `0` | `<export>/current_match.json` |
| `match_deltas.jsonl` | `--record` | `<export>/match_deltas.jsonl` |
| `pads_observed.json` | `--pads-map` | `<export>/pads_observed.json` |
| `heatmap_territory.png`, `heatmap_object_*.png` | `--heatmap` и доступен Pillow | `<export>/` |
| `matches/` | Автосохранение, если не указан `--no-autosave` | `<export>/matches/` |
| `minibattles/` | Web/minibattle backend | `<export>/minibattles/` |
| `tracker.lock` | `TrackerWeb` | `<export>/tracker.lock` |

Сохранение итогов всегда создаёт JSON, HTML, текстовый лог и replay; `--no-html` не отключает эти финальные артефакты ([goal4.py:4804-4829](../goal4.py#L4804)). `--out` меняет только JSON: HTML/log/replay остаются в `--export`. PNG теплокарты молча пропускаются, если Pillow не установлен ([goal4.py:4375-4379](../goal4.py#L4375)).

## 6. Безопасное использование `--export`

Для каждого нового live/offline-прогона используйте отдельный каталог:

```bat
.venv\Scripts\python.exe goal4.py --desktop --record --export "export\live_validation_%RANDOM%_%RANDOM%"
```

Этот приём уже применён в [Записать живые матчи.cmd:9](../Записать%20живые%20матчи.cmd#L9).

Не перезаписывайте пользовательские результаты:

- live-старт удаляет существующий stop-файл ([goal4.py:5686-5692](../goal4.py#L5686)); не указывайте важный файл как `--stop-file`;
- `--record` может открыть `match_deltas.jsonl` в режиме `w`;
- scan игнорирует `--export` для двух глобальных файлов и перезаписывает `ram_deltas.jsonl`;
- `--swap-file` после срабатывания удаляется;
- `--no-autosave` не означает «ничего не писать»;
- созданные frozen-лаунчером `tracker.log` и `crash.log` находятся рядом с EXE, а не обязательно в выбранном `--export`; `tracker.log` не создаётся при каждом запуске консольного EXE ([goal4_exe.py:16-31](../goal4_exe.py#L16), [goal4_exe.py:50-83](../goal4_exe.py#L50));
- один каталог web-экспорта нельзя одновременно использовать двумя `TrackerWeb`: создаётся блокировка `tracker.lock`. Режимы `--no-html`, `--scan`, `--deltas` и `--rebuild-archive` обходят создание `TrackerWeb` и эту блокировку ([tracker_web.py:44-67](../tracker_web.py#L44), [goal4.py:5799-5804](../goal4.py#L5799), [goal4.py:5842-5850](../goal4.py#L5842)).

## 7. Точки входа EXE и `.cmd`

### `Goal4Tracker.exe`

Точка входа `goal4_exe.py` переводит консоль в UTF-8 и при отсутствии stdout/stderr создаёт `<каталог EXE>/export/tracker.log`. `--quiet-console` скрывает собственную консоль только для frozen EXE и только если процесс единственный. Исключения: `--console`, `--help`, `-h`, `--deltas`, `--scan`, `--netplay`, `--no-html` ([goal4_exe.py:16-65](../goal4_exe.py#L16)). Необработанные исключения дописываются в `<каталог EXE>/export/crash.log`. Обычный `dist/Goal4Tracker.exe` является консольным, поэтому без `--quiet-console` и при доступных stdout/stderr пишет вывод в `cmd.exe`, а не в `tracker.log`.

### `Goal4TrackerDesktop.exe`

Windowed entry автоматически добавляет `--quiet-console`, а если не передан `--stream`, ещё и `--desktop` ([desktop_entry.py:8-16](../desktop_entry.py#L8)). У этой сборки нет stdout/stderr, поэтому диагностический вывод создаётся в `<каталог EXE>/export/tracker.log`. `--console` лишь исключает лаунчер из тихого скрытия консоли, но не добавляет windowed EXE консоль; `--no-browser` не меняет desktop-ветку. Ошибка показывает messagebox со ссылкой на `export/crash.log`.

### Готовые `.cmd`

- [Записать живые матчи.cmd:9](../Записать%20живые%20матчи.cmd#L9) запускает Desktop EXE с `--record --ball-debug --weather-debug` и уникальным `--export`.
- [Стрим.cmd:8](../Стрим.cmd#L8) запускает Desktop EXE с `--stream`.

Оба файла переходят в свой каталог и проверяют наличие Desktop EXE.

### CLI сборщика

`build_goal4_exe.py` принимает только отсутствие аргументов либо ровно `--desktop`; других аргументов, включая рабочий `--help`, нет ([build_goal4_exe.py:39-58](../build_goal4_exe.py#L39)). Подробности сборки — в [BUILD_AND_TEST.md](BUILD_AND_TEST.md).

## 8. Известный дефект `--rebuild-archive`

В `goal4.py` вызывается:

```python
архив = _архив_мод.АрхивМатчей(настройки.export)
архив.восстановить_индекс()
```

Но текущий класс `АрхивМатчей` не содержит метода `восстановить_индекс()` ([goal4.py:5842-5845](../goal4.py#L5842), [match_archive.py:295-456](../match_archive.py#L295)). Поэтому `--rebuild-archive` в текущем коде завершается `AttributeError`. Флаг существует в парсере, но **не является работающим способом восстановления архива**. Не используйте его на рабочих данных; обычное автосохранение и `matches/index.html` создаются без него.

## 9. Legacy/historical CLI `run_tracker.py`

`run_tracker.py` — исторический CLI. Текущий `goal4.py` импортирует из него подключение, разведчика ОЗУ и константы, но не вызывает legacy `главную()` ([goal4.py:77-85](../goal4.py#L77)). Legacy-парсер находится в [run_tracker.py:1820-1883](../run_tracker.py#L1820).

| Группа | Аргументы и defaults |
|---|---|
| Режимы | `--test`, `--track`, `--attach`, `--wait`, `--watch`, `--replay`, `--scan`, `--calibrate` — все false |
| Подключение | `--pid None`; `--emu <root>/Mednafen 0.9.48.C0_doom`; `--rom <root>/rom/Goal 3 NST [T358].nes`; `--timeout 20.0` |
| Вывод/остановка | `--report export/last_match.json`; `--stop-file export/stop.txt`; `--console-lines 100`; `--progress-seconds 2.0` |
| Scan | `--scan-rate 10`; `--mark-keys` |
| Replay/калибровка | `--movie-slot 0`; `--emu-fps 240`; `--sample-rate 240`; `--no-ff`; `--half-seconds 0`; `--seconds 300.0` |
| Калибровочные карты | `--phase-map export/phase_map.json`; `--address-map export/address_map.json` |
| Offline-анализ | `--diff-window НАЧАЛО КОНЕЦ` читает старый `export/ram_deltas.jsonl` |

Особенности и опасности:

- Без `--attach` legacy main может сам запустить Mednafen ([run_tracker.py:1898-1917](../run_tracker.py#L1898)).
- `--watch` включает `--attach --wait --calibrate`.
- `--replay` и `--scan` без attach могут требовать `.mcm` и ускорять эмуляцию до 240/480 FPS.
- У legacy CLI нет `--export`; основные файлы привязаны к глобальному `<root>/export`.
- `--diff-window` — единственный явно offline-анализ старого журнала дельт.
- Для текущей работы используйте `goal4.py`; legacy-флаги не являются продолжением текущего парсера.
