# Краткое пояснение к системной модели

## Что показывает

Две Mermaid-схемы описывают текущую локальную архитектуру Goal 4 Tracker:

- `system-context.mmd` — L1: оператор, Mednafen, браузер/Edge, OBS и граница трекера.
- `system-model.mmd` — L2/L3: захват RAM/WRAM, `СостояниеМатча`, netplay, web/Tk/Edge, хранение и offline-путь.

Стабильные ID узлов и рёбер совпадают с таблицами в `system-model.evidence.md`. Пунктир обозначает offline-путь, необязательный запуск или inferred внешнее поведение.

## Аудитория

Разработчики, сопровождающие трекер, и специалисты по интеграции, которым нужно понять владение данными, runtime-границы и подтверждённые связи без реконструкции всего кодового дерева.

## Область

Локальный Windows-процесс, чтение памяти существующего Mednafen, производная матчевая модель, loopback HTTP, desktop/browser presentation, локальные JSON/HTML/JSONL artefacts и offline playback. Внешняя облачная инфраструктура и изменение исходников в модель не входят.

## Известные пробелы

- WRAM поддерживается только для проверенной fingerprint-сборки Mednafen.
- Границы разметки поля в коде названы условными, не ROM-confirmed.
- OBS capture рассмотрен как inferred по setup-инструкциям, а не как проверенная runtime-реализация.
- Жизненный цикл Edge `stream-browser` profile не задокументирован кодом.
- Достижимость legacy `СерверКарты` из всех primary entry points не подтверждена.
- Точность inferred personal events и классификации контроллеров количественно не оценена.

Полный список с `unknown`/`medium` находится в evidence-каталоге.

## Порядок чтения

1. `docs/ARCHITECTURE.md` — назначение, границы, потоки и ownership.
2. `docs/diagrams/system-context.mmd` — внешний контекст.
3. `docs/diagrams/system-model.mmd` — внутренние модули и storages.
4. `docs/diagrams/system-model.evidence.md` — source refs, confidence и неизвестные области.
