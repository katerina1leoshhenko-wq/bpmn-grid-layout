# Отчёт по `annexB_main_grid_layout_to_be_v1.yaml`

## Назначение

Файл `annexB_main_grid_layout_to_be_v1.yaml` подготовлен для раскладки основной to-be BPMN-схемы по процессу приложения Б ГОСТ 58442 с BA-дополнениями.

Базовый BPMN-файл для применения раскладки:

```text
GOST-58442-AnnexB-v16-to-be-stormbpmn-safe.bpmn
```

Выходной тестовый файл после прогонки текущим скриптом:

```text
GOST-58442-AnnexB-v17-to-be-layout-test.bpmn
```

## Что учтено в YAML

### 1. Новые to-be элементы

Добавлены элементы, которых не было в исходной as-is раскладке:

- `gw_C_IOInvolved` — шлюз «ИО привлечена договором?» у Подрядчика;
- `start_K` — стартовое событие процесса Заказчика;
- `gw_K_IOInvolved` — шлюз «ИО привлечена договором?» у Заказчика;
- `call_K_Recontrol` — повторный вызов Б.2 после получения откорректированной РД;
- `start_IO` — стартовое событие процесса Инженерной организации.

### 2. Обновлённые типы Б.2

Элементы входного контроля теперь описаны как `callActivity`:

- `sp_IncomingControl_C`;
- `sp_IncomingControl_K`;
- `sp_IncomingControl_IO`.

Это соответствует to-be семантике: Б.2 моделируется как переиспользуемый процесс, а на основной схеме вызывается ссылочно.

### 3. Новые sequence flow

Добавлены маршруты для новых потоков:

- `sf_C_IO_yes`;
- `sf_C_IO_no`;
- `sf_K_start_receive`;
- `sf_K_IO_yes`;
- `sf_K_IO_no`;
- `sf_K_IO_to_def`;
- `sf_K_Recontrol_Defects`;
- `sf_IO_start_receive`.

Также обновлена логика маршрутов:

- `sf_C_def_no`;
- `sf_K_control_gateway`;
- `sf_K_Resubmit`.

### 4. Совместимость с текущим `bpmn_grid_layout.py`

YAML намеренно использует только те route-типы, которые поддерживаются текущей версией скрипта:

- `horizontal`;
- `orthogonal`;
- `vertical_message`;
- `bottom_loop`;
- `top_loop`.

Поля будущей канальной модели вынесены в `routing_notes`, чтобы не ломать текущий скрипт.

## Проверки

Выполнены проверки:

```text
YAML parse — OK
Количество nodes — 55
Количество edges — 41
Отсутствующие node id — 0
Отсутствующие edge id — 0
Генерация BPMN текущим скриптом — OK
XML parse результата — OK
Дублирующиеся id — 0
Битые BPMNShape ссылки — 0
Битые BPMNEdge ссылки — 0
```

## Как запускать

В `run_layout.py` можно временно указать:

```python
input_bpmn = BASE_DIR / "GOST-58442-AnnexB-v16-to-be-stormbpmn-safe.bpmn"
layout_yaml = BASE_DIR / "annexB_main_grid_layout_to_be_v1.yaml"
output_bpmn = BASE_DIR / "GOST-58442-AnnexB-v17-to-be-layout-test.bpmn"
```

Или запустить напрямую:

```bash
python bpmn_grid_layout.py "GOST-58442-AnnexB-v16-to-be-stormbpmn-safe.bpmn" annexB_main_grid_layout_to_be_v1.yaml GOST-58442-AnnexB-v17-to-be-layout-test.bpmn
```

## Важное ограничение

Этот YAML раскладывает только основную collaboration-диаграмму `BPMNDiagram_Main`.

Отдельная диаграмма Б.2 (`BPMNDiagram_B2`) сохраняется в BPMN-файле и не пересчитывается этим YAML. Это сделано намеренно: сначала стабилизируем основную to-be схему, затем при необходимости добавим отдельный YAML для Б.2.
