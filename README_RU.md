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
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

[English](README.md) | **Русский** | [Сайт](https://v0val0x.github.io/DroidPath/) | [Видео, 60 секунд](https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/droidpath_v2.6_60s_web.mp4) | [Руководство](docs/guide_ru.md)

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

**npm.** Использует файл `droidpath-mcp`, который уже лежит в `~/.droidpath/bin` или в `PATH`:

```bash
npx -y droidpath start --configure
```

**Python SDK**

```bash
pip install droidpath
```

**Без компьютера.** [Приложение Companion](android-app) (arm64) запускает DroidPath прямо на телефоне.

</details>

Затем попросите агента:

> Открой настройки на моём телефоне, зайди в «Батарею» и скажи, сколько осталось заряда.

Если что-то не подключается, `npx -y droidpath doctor` проверит adb, телефон, помощника и настройки клиентов. `npx -y droidpath doctor --fix` дополнительно выполняет безопасные исправления (запуск сервера adb, adb forward) и печатает команды для остального.

## Как это работает

Многие агенты делают скриншот, спрашивают у модели, куда нажать, и повторяют это на каждом шаге. DroidPath читает дерево доступности: тот же список кнопок и подписей, который Android отдаёт программам чтения с экрана.

1. **Читает названия, а не пиксели.** Агент получает «Маршруты, кнопка, 209, 1696», и ему не нужно искать её на картинке.
2. **Запоминает маршруты.** Шаги, которые привели на новый экран, сохраняются в карте. В следующий раз один вызов `android_navigate_to_node` проходит весь известный путь.
3. **Останавливается, когда это важно.** Оплата, отправка и удаление возвращают `requires_confirmation`. Поля паролей скрываются ещё на телефоне. Навигация, ожидание и прямой ввод останавливаются на экранах, которые Android помечает как защищённые.

Чтение экрана заняло `37.68 мс` на Pixel 10a, а PNG-скриншот через adb `704.4 мс` ([лог](benchmarks/logs/agentic_live_2026-12-08.json), [методика](docs/benchmarks.md)).

## Где он слабее

- **Игры, карты и нарисованное.** Если приложение не описало элемент для Android, в дереве его не будет. В демо выше названий кофеен из списка результатов в дереве нет. Параметр `include_vision: true` добавляет скриншот.
- **Полное дерево не маленькое.** Живой экран может занять около 2 900 токенов ([лог](benchmarks/logs/agentic_live_2026-12-08.json)), это больше одного скриншота. Экономия появляется на известных маршрутах, где дерево не нужно на каждом шаге.
- **iOS.** DroidPath работает только с Android.
- **Публичный бенчмарк.** Надёжного результата AndroidWorld пока нет. Первый пилот дал 0 из 20, мы [его опубликовали](benchmarks/androidworld/RESULTS_2026-12-08.md), а потом нашли ошибки стенда, из-за которых он недействителен. Стенд исправлен, прогон с моделью ещё впереди.

## С чего начать

| Что вы хотите | Куда идти |
|---|---|
| Управлять телефоном из Cursor, Claude, Gemini или VS Code | [Настройка клиентов](docs/integrations.md) |
| Писать на Python код, который управляет телефоном | [Python SDK](packages/droidpath-sdk-python/README.md) |
| Превратить сессию агента в повторяемый тест | [Рецепты](recipes/README.md) и `droidpath export-test` |
| Использовать Anthropic computer use на Android | [Адаптер](docs/computer-use.md) |
| Подключиться к телефону в другой сети | [Свой relay](docs/relay.md) |
| Запускать много эмуляторов в Docker | [Headless-режим](docs/headless-docker.md) |
| Пользоваться без программирования | [DroidPath для всех](docs/for-everyone.md) |

Все 15 инструментов, архитектура и сборка из исходников описаны в [руководстве](docs/guide_ru.md). Чем DroidPath отличается от mobile-mcp, Droidrun, Maestro и Appium, со ссылками на источники: [сравнение](docs/comparison.md).

## Как помочь

[Задачи для первого вклада](docs/good_first_issues.md) небольшие и расписаны по шагам. Полезнее всего сообщения об ошибках с моделью телефона и версией Android, потому что каждый производитель что-то меняет. Подробнее в [CONTRIBUTING](CONTRIBUTING.md) и [политике безопасности](SECURITY.md).

Если DroidPath сэкономил вам время, звезда поможет другим его найти.

[Лицензия MIT](LICENSE)
