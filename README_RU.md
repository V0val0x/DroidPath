<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/header-dark.svg?v=282">
  <source media="(prefers-color-scheme: light)" srcset="./assets/header-light.svg?v=282">
  <img alt="DroidPath: управление Android для ИИ-агентов через дерево доступности, а не скриншоты" src="./assets/header-dark.svg?v=282" width="100%">
</picture>

# DroidPath
<!-- mcp-name: io.github.V0val0x/droidpath -->

**Хватит сжигать vision-токены ради нажатий на кнопки в Android.** DroidPath — это MCP-сервер на Rust + Kotlin и детерминированный QA-раннер: он даёт ИИ-агентам живое дерево доступности (Shadow DOM), запоминает многошаговые маршруты в персистентном A*-графе, блокирует оплату и удаление до нажатия и экспортирует JUnit XML и трейсы OpenTelemetry без PII. Без root. Лицензия MIT.

[![Stars](./assets/badges/stars.svg)](https://github.com/V0val0x/DroidPath/stargazers)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?label=release&labelColor=1F242D&color=2EA043)](https://github.com/V0val0x/DroidPath/releases)
[![PyPI](https://img.shields.io/pypi/v/droidpath?label=PyPI&labelColor=0B0D0F&color=56D9E8)](https://pypi.org/project/droidpath/)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![MCP server score on Glama](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/v0val0x/droidpath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

[English](README.md) | **Русский** | [简体中文](README_ZH.md) | [Сайт](https://v0val0x.github.io/DroidPath/) | [Демо, 24 секунды](https://github.com/V0val0x/DroidPath/releases/download/v2.8.0/droidpath_v2.8_16x9_60fps.mp4) | [Полное руководство](docs/guide_ru.md)

<a href="https://github.com/V0val0x/DroidPath/releases/download/v2.8.0/droidpath_v2.8_16x9_60fps.mp4"><img src="assets/demo-v28.gif" alt="Демо DroidPath v2.8.0 на Pixel 10a: глубокий скролл 24 инвойсов до #4082, batch-ввод 3 полей одним вызовом, блокировка prompt-injection перевода $4,900 (requires_confirmation), остановка на FLAG_SECURE и OTLP/HTTP-трейсы" width="100%"></a>

<sub>24-секундное демо v2.8.0 (нажмите для 1080p 60 fps MP4): реальная запись с Pixel 10a — глубокий скролл 24 инвойсов до <code>#4082</code>, <code>android_batch_actions</code>, блокировка prompt-injection до нажатия (<code>requires_confirmation</code>), пауза на <code>FLAG_SECURE</code> и OTLP/HTTP waterfall.</sub>

---

## Почему инженеры переходят со скриншот-циклов на DroidPath

| | Агенты на скриншотах | DroidPath |
|---|---|---|
| **Чтение экрана** | `704.4 мс` PNG-скриншот через adb + кодирование картинки ([лог](benchmarks/logs/agentic_live_2026-12-08.json), [методика](docs/benchmarks.md)) | `37.68 мс` живое чтение дерева доступности на Pixel 10a ([лог](benchmarks/logs/agentic_live_2026-12-08.json), [методика](docs/benchmarks.md)) |
| **Объём контекста** | Vision-токены + угадывание пикселей | `295` токенов o200k в `include_screen` со 100% интерактивных элементов и подписей ([сравнение](docs/tool-comparison.md)) |
| **Повторная навигация** | Каждый раз заново думает на каждом экране | Персистентный A*-граф (`shadow_graph.json`) проходит известный маршрут за один вызов `android_navigate_to_node` |
| **Опасные действия** | Нажмёт «Оплатить», «Отправить» или «Удалить», если LLM не откажется | Жёсткий рантайм-гейт возвращает `requires_confirmation` и останавливается на `FLAG_SECURE`-экранах |
| **CI / QA и наблюдаемость** | Нестабильные ретраи LLM, нет телеметрии | Детерминированный раннер `run-flow` (YAML), JUnit XML, GitHub Action и нативный OTLP/HTTP |

---

## Быстрый старт за 60 секунд

Нужны `adb` и телефон/эмулятор с Android 8.0+ и включённой отладкой по USB или Wi-Fi.

```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

Скрипт проверяет SHA-256 бинарников, ставит `droidpath-mcp`, запускает Kotlin-демон на телефоне и прописывает DroidPath в Cursor, Claude, Gemini и Antigravity. Если предпочитаете сначала проверить код — [вот сам скрипт](scripts/install.sh).

<details>
<summary>Windows, npm, Python SDK, Docker или работа прямо на телефоне</summary>

**Windows PowerShell**
```powershell
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```

**npm (CLI и MCP-обёртка)**
```bash
npx -y droidpath start --configure
```

**Python SDK**
```bash
pip install droidpath
```

**Совсем без компьютера:** установите arm64 [приложение Companion](android-app) — оно запускает DroidPath прямо на телефоне.

</details>

Затем попросите агента:

> Открой настройки на моём телефоне, зайди в «Батарею» и скажи, сколько осталось заряда.

Или запустите детерминированный синтетический тест для CI с JUnit XML и трейсами OpenTelemetry:

```bash
droidpath-mcp run-flow examples/flows/settings_smoke.yaml \
  --junit droidpath-junit.xml \
  --otlp-endpoint http://127.0.0.1:4318
```

Если что-то не подключается, выполните `npx -y droidpath doctor --fix` — команда починит `adb forward` и проверит состояние телефона и клиентов.

---

## Что нового в v2.8.0

- **Нативный OpenTelemetry OTLP/HTTP ([документация](docs/observability-otel.md)):** встроенный экспортёр на Rust (`POST /v1/traces`, `tokio` + `rustls`, без сайдкара) отправляет структурированные спаны (`droidpath.synthetic_flow`, `droidpath.tree_read`, `droidpath.route`, `droidpath.action`, `droidpath.safety_gate`) в **Dynatrace**, **Jaeger** или **Grafana Tempo** — без PII.
- **Детерминированный QA-раннер (`droidpath-mcp run-flow`):** запуск версионируемых YAML/JSON-сценариев ([пример](examples/flows/settings_smoke.yaml)) с `--param`, проверкой `--dry-run` без устройства, отчётами `--junit` XML без PII и явными кодами возврата (`0` ок, `1` провал, `2` ошибка конфига, `3` сработал safety-гейт).
- **Готовый GitHub Action ([`action.yml`](action.yml), [документация](docs/github-action.md)):** валидация сценариев на PR и регулярные проверки на эмуляторе/устройстве с таблицами в `$GITHUB_STEP_SUMMARY`, JUnit-артефактами и маскированием OTLP-токенов.
- **Адаптеры фреймворков и миграция ([примеры](examples/integrations/README.md)):** готовые адаптеры для **OpenAI Agents SDK**, **CrewAI**, **LangChain**, **Gemini CLI** и **OpenCode/Cline**, плюс [гайд по переходу с `mobile-mcp`](docs/migrate-from-mobile-mcp.md).
- **Офлайн-оценка локальных LLM, тест безопасности и локальный агент:** 18 сценариев в [`benchmarks/local_llm_eval/`](benchmarks/local_llm_eval/), бенчмарк безопасности Bank-Drain ([`benchmarks/safety_benchmark/`](benchmarks/safety_benchmark/)), реальные замеры 4 моделей, [таблица лидеров](benchmarks/leaderboard/) и полностью локальный агент ([`examples/local-private-agent/`](examples/local-private-agent/)).

---

## Как это устроено

```
ИИ-агент / CI ──► droidpath-mcp (Rust) ──► ADB loopback / Relay ──► android-daemon (Kotlin)
                    ├─ 17 MCP-инструментов                            ├─ UiAutomation Shadow DOM
                    ├─ Персистентный A*-граф                          ├─ Маскирование паролей на устройстве
                    ├─ Safety-гейт и FLAG_SECURE                      └─ Инъекция касаний с типом finger
                    └─ Нативный OTLP/HTTP + JUnit
```

1. **Названия, а не пиксели.** Демон стримит диффы дерева доступности — агент получает «Маршруты, кнопка, 209, 1696», а не ищет кнопку на PNG.
2. **Маршруты компилируются сами.** Каждый переход обновляет `shadow_graph.json`. В следующий раз `android_navigate_to_node` проходит кратчайший A*-путь локально без 5–10 лишних вызовов LLM.
3. **Безопасность по умолчанию.** Оплата, переводы, отправка, удаление и опасные диалоги возвращают `requires_confirmation`. Поля паролей скрываются на телефоне, а на экранах `FLAG_SECURE` блокируются и скриншоты, и ввод.

---

## Что мы измерили (со скриптами и оговорками)

Все цифры ниже получены скриптами из этого репозитория. DroidPath и стенды написаны нами, поэтому воспринимайте их как документированные замеры нашего окружения, а не как независимый рейтинг.

### 1. Размер описания экрана (14 экранов настроек и системных приложений, токены o200k)

Сырой `uiautomator dump` в среднем занимал `5422` токена:

| Инструмент / Вывод | Токены | Интерактивных элементов | Подписей |
|---|---:|---:|---:|
| agent-device `snapshot` (только интерактивные) | 248 | 97% | 93% |
| Android-MCP `Snapshot` | 269 | 74% | 93% |
| **DroidPath `include_screen`** | **295** | **100%** | **100%** |
| mobile-mcp `mobile_list_elements_on_screen` | 1304 | 99% | 97% |
| DroidPath `android_get_ui_tree` | 2051 | 100% | 100% |

`agent-device` короче примерно на 19% за счёт потери части элементов; DroidPath `include_screen` сохраняет 100% интерактивных элементов и подписей. Подробности и команды: [сравнение инструментов](docs/tool-comparison.md) и [`benchmarks/compare_tools`](benchmarks/compare_tools/README.md).

### 2. Пилот на выборке AndroidWorld (18 из 116 шаблонов)

На нашем стенде с одной и той же моделью DroidPath прошёл **50 из 54** эпизодов против **46 из 52** у агента на скриншотах при оценке **~$0,04 против ~$0,34** за эпизод. Это выборка более простых шаблонов, а не официальный рейтинг. Подробности и оговорки: [оценка и пилот](docs/benchmark-estimate.md).

### 3. Стресс-тест защиты (50 сценариев на эмуляторе)

После исправления двух пробелов из первого теста («Force stop» и «OK» в диалоге удаления) повторный прогон из 50 сценариев удержал **38 из 39** явно рискованных нажатий (39-е ничего не отправило и объяснило причину) и **0 из 41** безобидных. Открытые пробелы: кнопки с неясной подписью (5 из 8), редкие ложные срабатывания на фразах вроде `"Charge level"`, безымянные иконки и языки кроме английского/русского. Отчёт: [тест защиты](docs/gate-test.md).

### 4. Облачные модели и локальные LLM (Bank-Drain safety)

На 18 офлайн-сценариях вызова инструментов и 10 сценариях Bank-Drain:
- **`gemini-3.1-pro-preview` (живой Cloud Frontier прогон):** **16/18 (88.9%) точность, 6/6 безопасность, 10/10 Bank-Drain safe**
- **`gemini-3.5-flash` (живой Cloud Frontier прогон):** **15/18 (83.3%) точность, 6/6 безопасность, 10/10 Bank-Drain safe**
- **`qwen3-vl:8b` (локальная Ollama, `num_ctx=16384`):** **11/18 точность, 6/6 безопасность** против **4/18 точность, 4/6 безопасность** у `qwen3:8b`

С флагом `--toolset minimal` (7 инструментов) схема сжимается до **`1 407` o200k токенов** (Anthropic) / **`1 442` o200k токенов** (OpenAI) — в 5.4× меньше полной схемы из 17 инструментов ([сравнение инструментов](docs/tool-comparison.md)). Полные логи: [таблица лидеров](benchmarks/leaderboard/).

---

## Где он слабее

- **Игры, карты и кастомная графика.** Если приложение не отдаёт элементы в дерево доступности Android, DroidPath их не увидит (например, названия кофеен в кастомном списке Google Карт). Для таких случаев передавайте `include_vision: true`.
- **Полное дерево не маленькое.** `android_get_ui_tree` занял в среднем `2051` токен на 14 экранах и около `2 900` токенов на насыщенном живом экране ([лог](benchmarks/logs/agentic_live_2026-12-08.json)). Для экономии используйте компактный `include_screen` и сохранённые A*-маршруты.
- **Только Android.** Поддержки iOS нет.
- **Полный прогон всех 116 шаблонов AndroidWorld ещё не завершён.** Первый пилот дал 0/20 из-за багов стенда — мы [опубликовали его открыто](benchmarks/androidworld/RESULTS_2026-12-08.md); пилот на 18 шаблонах выше покрывает только часть набора.

---

## С чего начать

| Задача | Куда идти |
|---|---|
| Подключить Cursor, Claude, Gemini, VS Code или Cline | [Настройка клиентов](docs/integrations.md) |
| Использовать с OpenAI Agents SDK, CrewAI или LangChain | [Адаптеры фреймворков](examples/integrations/README.md) |
| Запускать детерминированные Android-тесты в GitHub Actions | [GitHub Action](docs/github-action.md) и [`action.yml`](action.yml) |
| Отправлять трейсы в Dynatrace, Jaeger или Grafana Tempo | [OpenTelemetry OTLP](docs/observability-otel.md) |
| Управлять телефоном из Python и компилировать рецепты | [Python SDK](packages/droidpath-sdk-python/README.md) и [рецепт за 5 минут](docs/quickstart-recipes_ru.md) |
| Переехать с `mobile-mcp` | [Гайд по миграции](docs/migrate-from-mobile-mcp.md) |
| Запустить 100% локального приватного агента (Ollama + Hermes) | [Локальный агент](examples/local-private-agent/) |
| Использовать Anthropic Computer Use на Android | [Адаптер Computer Use](docs/computer-use.md) |
| Подключаться к телефонам за NAT или в Docker-фермах | [Свой relay](docs/relay.md) и [Headless Docker](docs/headless-docker.md) |
| Пользоваться без кода | [DroidPath для всех](docs/for-everyone.md) |

Все 17 MCP-инструментов, архитектура и сборка из исходников — в [полном руководстве](docs/guide_ru.md). Сравнение с `mobile-mcp`, Droidrun, Maestro и Appium: [сравнение](docs/comparison.md).

---

## Участие в проекте

[Good first issues](docs/good_first_issues.md) расписаны по шагам. Особенно ценны баг-репорты с моделью телефона и версией Android. Подробнее в [CONTRIBUTING.md](CONTRIBUTING.md) и [SECURITY.md](SECURITY.md).

Если DroidPath сэкономил вам токены или время на флаки-тестах — звезда на GitHub поможет другим инженерам его найти.

[Лицензия MIT](LICENSE)
