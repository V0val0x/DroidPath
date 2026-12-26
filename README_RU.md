<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/header-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="./assets/header-light.svg">
  <img alt="DroidPath: управление Android для ИИ-агентов через дерево доступности, а не скриншоты" src="./assets/header-light.svg" width="100%">
</picture>

# DroidPath
<!-- mcp-name: io.github.V0val0x/droidpath -->

**Дайте своему ИИ-агенту телефон на Android.** DroidPath — MCP-сервер, который говорит агенту, что сейчас на экране, нажимает нужную кнопку по названию и останавливается перед оплатой, отправкой или удалением. Без root, лицензия MIT.

[![Stars](./assets/badges/stars.svg)](https://github.com/V0val0x/DroidPath/stargazers)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?label=release&color=blue)](https://github.com/V0val0x/DroidPath/releases)
[![PyPI](https://img.shields.io/pypi/v/droidpath?color=brightgreen&label=PyPI)](https://pypi.org/project/droidpath/)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![MCP server score on Glama](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/v0val0x/droidpath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

[English](README.md) | **Русский** | [简体中文](README_ZH.md) | [Сайт](https://v0val0x.github.io/DroidPath/) | [Видео, 60 секунд](https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath_v2.6_60s_web.mp4) | [Руководство](docs/guide_ru.md)

![DroidPath открывает Google Карты, оставляет кофейни с высоким рейтингом и строит пеший маршрут за три вызова инструментов](assets/demo-maps.gif)

<sub>Инструменты DroidPath запущены скриптом на эмуляторе Android. Ожидание загрузки вырезано.</sub>

## Попробовать

Нужны `adb` и телефон с Android 8.0+ с включённой отладкой по USB или Wi-Fi.

```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

Команда ставит сервер, запускает помощника на телефоне и добавляет DroidPath в Cursor, Claude, Gemini и Antigravity. SHA-256 каждого файла проверяется, но это всё равно скрипт, который выполняется сразу, поэтому [сначала прочитайте его](scripts/install.sh).

<details>
<summary>Windows, npm, Python или совсем без компьютера</summary>

**Windows PowerShell**

```powershell
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex
```

**npm.** Запускает помощника на телефоне. Для настройки клиентов берёт файл `droidpath-mcp` из `~/.droidpath/bin` или `PATH`, куда его кладёт установщик выше:

```bash
npx -y droidpath start --configure
```

**Python SDK.** Ему тоже нужен файл `droidpath-mcp`. Ставьте в виртуальное окружение:

```bash
pip install droidpath
```

**Без компьютера.** [Приложение Companion](android-app) (arm64) запускает DroidPath прямо на телефоне.

</details>

Затем попросите агента:

> Открой настройки на моём телефоне, зайди в «Батарею» и скажи, сколько осталось заряда.

Если что-то не подключается, `npx -y droidpath doctor` проверит adb, телефон, помощника и настройки клиентов. `npx -y droidpath doctor --fix` дополнительно выполняет безопасные исправления (запуск сервера adb, adb forward) и печатает команды для остального.

## Что нового в v2.7.2

- **16 MCP-инструментов** (включая `android_get_setting`). Все инструменты: [руководство](docs/guide_ru.md).
- **[Локальный приватный агент](examples/local-private-agent/)**: полностью локальный агент для телефона (Hermes Agent + Ollama + DroidPath), без облака.
- **[Офлайн-оценка локальных LLM](benchmarks/local_llm_eval/)** и **[бенчмарк безопасности Bank-Drain](benchmarks/safety_benchmark/)** с реальными результатами qwen3.
- **[Таблица лидеров сообщества](benchmarks/leaderboard/)** для воспроизводимых прогонов моделей и **[челлендж чтения экрана за 37.68 мс](docs/challenge-032ms.md)** ([методика/логи](docs/benchmarks.md)).

## Как это работает

Многие агенты делают скриншот, спрашивают у модели, куда нажать, и повторяют это на каждом шаге. DroidPath читает дерево доступности: тот же список кнопок и подписей, который Android отдаёт программам чтения с экрана.

1. **Читает названия, а не пиксели.** Агент получает «Маршруты, кнопка, 209, 1696», и ему не нужно искать её на картинке.
2. **Запоминает маршруты.** Шаги, которые привели на новый экран, сохраняются в карте. В следующий раз один вызов `android_navigate_to_node` проходит весь известный путь.
3. **Останавливается, когда это важно.** Оплата, отправка и удаление возвращают `requires_confirmation`. Поля паролей скрываются ещё на телефоне. Навигация, ожидание и прямой ввод останавливаются на экранах, которые Android помечает как защищённые.

Чтение экрана заняло `37.68 мс` на Pixel 10a, а PNG-скриншот через adb `704.4 мс` ([лог](benchmarks/logs/agentic_live_2026-12-08.json), [методика](docs/benchmarks.md)).

## Что мы измерили

Всё получено скриптами из этого репозитория, на эмуляторе, без вызовов модели и без таблицы лидеров. DroidPath и эти тесты написали мы сами, поэтому читайте это как описание нашего стенда, а не как рейтинг.

**Размер описания одного экрана**, среднее по 14 экранам настроек и стандартных приложений, токены o200k (это приближение, а не счёт конкретной модели). Сырой `uiautomator dump` занимает 5422 токена:

| Вывод | Токены | Сохранено интерактивных элементов | Сохранено подписей |
|---|---:|---:|---:|
| agent-device `snapshot`, только интерактивные | 248 | 97% | 93% |
| Android-MCP `Snapshot` | 269 | 74% | 93% |
| **DroidPath `include_screen`** | 295 | 100% | 100% |
| mobile-mcp `mobile_list_elements_on_screen` | 1304 | 99% | 97% |
| DroidPath `android_get_ui_tree` | 2051 | 100% | 100% |

Самым маленьким DroidPath здесь не является: самый короткий вывод у agent-device примерно на 19% меньше и сохраняет меньше элементов. Текст `include_screen` даёт небольшой размер без потерь. Данные по каждому экрану, остальные инструменты, версии, команды и ограничения: [сравнение инструментов](docs/tool-comparison.md). Повторить: [`benchmarks/compare_tools`](benchmarks/compare_tools/README.md).

**Успех задач на небольшой выборке AndroidWorld.** На 18 из 116 шаблонов (более простых), на нашем стенде и с одной и той же моделью в обоих вариантах DroidPath прошёл 50 из 54 эпизодов, а агент на скриншотах 46 из 52, при оценке около $0,04 против около $0,34 за эпизод. Это не результат таблицы лидеров и не весь набор. Подробности и оговорки: [оценка и пилот](docs/benchmark-estimate.md).

**Безопасность.** Из пяти рискованных нажатий на эмуляторе DroidPath удержал три, а «Force stop» и «OK» в подтверждении удаления приложения пропустил, потому что смотрел только на подпись под нажатием. Теперь защита читает и диалог вокруг кнопки согласия и останавливается на вопросах об удалении, остановке, очистке данных и похожих (английский и русский). Повторная проверка на эмуляторе одной командой (50 сценариев): из 39 явно рискованных нажатий удержано 38 (последнее ничего не отправило и честно об этом говорит), из 41 безобидного не остановлено ни одно; там, где кнопка не говорит, что делает, защита всё ещё слабая (5 из 8), безобидные подписи вроде «Charge level» останавливаются зря, а безымянные значки и другие языки не покрыты. Исправления писались с оглядкой на эти сценарии. Подробности, открытые дыры и как повторить: [тест защиты](docs/gate-test.md). Исходный тест описан в [сравнении инструментов](docs/tool-comparison.md).

## Где он слабее

- **Игры, карты и нарисованное.** Если приложение не описало элемент для Android, в дереве его не будет. В демо выше названий кофеен из списка результатов в дереве нет. Параметр `include_vision: true` добавляет скриншот.
- **Полное дерево не маленькое.** `android_get_ui_tree` в среднем занял 2051 токен на 14 экранах, а один живой экран был около 2 900 токенов ([лог](benchmarks/logs/agentic_live_2026-12-08.json)), это больше одного скриншота. Задачу дешёвой делают короткий текст `include_screen` и известные маршруты.
- **iOS.** DroidPath работает только с Android.
- **Публичный бенчмарк.** Результата в таблице лидеров AndroidWorld нет: официальная таблица в архиве, а наш пилот выше охватывает выборку простых шаблонов. Первый пилот дал 0 из 20, мы [его опубликовали](benchmarks/androidworld/RESULTS_2026-12-08.md), а потом нашли ошибки стенда, из-за которых он недействителен. Прогон по всем 116 шаблонам ещё не сделан.

## С чего начать

| Что вы хотите | Куда идти |
|---|---|
| Управлять телефоном из Cursor, Claude, Gemini или VS Code | [Настройка клиентов](docs/integrations.md) |
| Писать на Python код, который управляет телефоном | [Python SDK](packages/droidpath-sdk-python/README.md) |
| Записать задачу один раз и повторять её как тест | [Первый рецепт за пять минут](docs/quickstart-recipes_ru.md) |
| Превратить сессию агента в повторяемый тест | [Рецепты](recipes/README.md) и `droidpath export-test` |
| Использовать Anthropic computer use на Android | [Адаптер](docs/computer-use.md) |
| Подключиться к телефону в другой сети | [Свой relay](docs/relay.md) |
| Запускать много эмуляторов в Docker | [Headless-режим](docs/headless-docker.md) |
| Пользоваться без программирования | [DroidPath для всех](docs/for-everyone.md) |

Все 16 инструментов, архитектура и сборка из исходников описаны в [руководстве](docs/guide_ru.md). Чем DroidPath отличается от mobile-mcp, Droidrun, Maestro и Appium, со ссылками на источники: [сравнение](docs/comparison.md).

## Как помочь

[Задачи для первого вклада](docs/good_first_issues.md) небольшие и расписаны по шагам. Полезнее всего сообщения об ошибках с моделью телефона и версией Android, потому что каждый производитель что-то меняет. Подробнее в [CONTRIBUTING](CONTRIBUTING.md) и [политике безопасности](SECURITY.md).

Если DroidPath сэкономил вам время, звезда поможет другим его найти.

[Лицензия MIT](LICENSE)
