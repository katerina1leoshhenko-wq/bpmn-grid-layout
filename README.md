# BPMN Grid Layout Kit

Небольшой Python-инструмент для воспроизводимой раскладки BPMN 2.0 диаграмм по сетке. Он меняет только визуальную часть BPMN-DI: координаты элементов, размеры пулов и waypoints у связей. Бизнес-семантика процесса остается в исходном `.bpmn`.

Проект оформлен как демонстрационный кейс: в репозитории оставлены движок, краткая документация и два примера обработки данных без старых промежуточных версий.

## Что делает скрипт

- пересчитывает `dc:Bounds` для элементов из YAML-описания;
- перестраивает `di:waypoint` для sequence flows, message flows и data associations;
- рассчитывает размеры пулов после размещения элементов;
- сохраняет результат в новый `.bpmn` файл.

YAML становится источником правды для раскладки. Диаграмма настраивается через `lane`, `col`, `slot`, локальные `dx/dy` и тип маршрута ребра.

## Быстрый старт

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe bpmn_grid_layout.py `
  examples\as-is\input.bpmn `
  examples\as-is\layout.yaml `
  examples\as-is\output-local.bpmn
```

После запуска откройте выходной `.bpmn` файл в BPMN-редакторе и проверьте читаемость диаграммы: дорожки, направление потоков, возвратные ветки и отсутствие критичных пересечений.

## CLI

```bash
python bpmn_grid_layout.py <input.bpmn> <layout.yaml> <output.bpmn>
```

Пример для второго сценария:

```bash
python bpmn_grid_layout.py examples/to-be/input.bpmn examples/to-be/layout.yaml examples/to-be/output-local.bpmn
```

## Модель сетки

```text
x = origin_x + column * cell_width + dx
y = origin_y + lane_index * lane_height + slot_y + dy
```

Элемент привязывается к центру ячейки:

```text
bounds.x = center_x - width / 2
bounds.y = center_y - height / 2
```

Пример базовых параметров:

```yaml
grid:
  origin_x: 170
  origin_y: 160
  cell_width: 230
  lane_height: 430
```

## Поддерживаемые маршруты

- `straight`
- `horizontal`
- `orthogonal`
- `orthogonal_channel`
- `branch_down`
- `branch_up`
- `loop_channel`
- `message_channel`
- `vertical_message`
- `data_short`
- `data_local`
- `bottom_loop`
- `top_loop`

## Состав репозитория

- `bpmn_grid_layout.py` - основной CLI и движок раскладки.
- `run_layout.py` - локальный runner для ручного запуска из IDE.
- `examples/as-is` - исходная диаграмма, YAML-раскладка и один готовый результат.
- `examples/to-be` - второй сценарий с исходной диаграммой, YAML и готовым результатом.
- `docs/grid-layout-notes.md` - заметки по модели раскладки.
- `CASE_STUDY.md` - краткая рамка кейса для обсуждения на собеседовании.

## Проверка результата

Минимальная техническая проверка:

```powershell
.\.venv\Scripts\python.exe bpmn_grid_layout.py `
  examples\to-be\input.bpmn `
  examples\to-be\layout.yaml `
  examples\to-be\output-local.bpmn
```

Если команда завершается без ошибок, XML успешно пересобран. Финальная приемка все равно визуальная: важно открыть результат в BPMN-редакторе и проверить, что диаграмма пригодна для чтения и обсуждения.

## Ограничения

- Инструмент не меняет BPMN-семантику.
- Элементы, которых нет в исходном BPMN, выводятся как предупреждения.
- Для промышленного использования нужны дополнительные проверки качества диаграммы.
