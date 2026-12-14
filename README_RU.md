<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/header-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="./assets/header-light.svg">
  <img alt="DroidPath: управление Android для ИИ-агентов через дерево доступности, а не скриншоты" src="./assets/header-light.svg" width="100%">
</picture>

# DroidPath
<!-- mcp-name: io.github.V0val0x/droidpath -->

<div align="center">

### Управляйте телефоном Android из ИИ-агента: известный маршрут за один вызов LLM

[![PyPI](https://img.shields.io/pypi/v/droidpath?color=brightgreen&label=PyPI)](https://pypi.org/project/droidpath/)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?label=release&color=blue)](https://github.com/V0val0x/DroidPath/releases)
[![Stars](./assets/badges/stars.svg)](https://github.com/V0val0x/DroidPath/stargazers)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![CodeQL](https://github.com/V0val0x/DroidPath/actions/workflows/codeql.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/codeql.yml)
[![V0val0x/DroidPath MCP server](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![DroidPath MCP server on mcprush](https://mcprush.com/badge/droidpath-mcp/compact.svg)](https://mcprush.com/to/droidpath-mcp?ref=badge)
[![Platforms: Windows, Linux, macOS, Android](./assets/badges/platforms.svg)](https://github.com/V0val0x/DroidPath)
[![License: MIT](./assets/badges/license.svg)](./LICENSE)

[English Version](README.md) | **Русская версия** | [Лендинг](https://v0val0x.github.io/DroidPath/) | [Релизное видео](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4) | [Python SDK](packages/droidpath-sdk-python/README.md) | [Computer-Use](docs/computer-use.md) | [Companion](android-app) | [Для всех](docs/for-everyone.md) | [Интеграции](docs/integrations.md) | [Бенчмарки](docs/benchmarks.md) | [Сравнение](docs/comparison.md) | [Cloud Relay](docs/relay.md) | [Пресс-кит](docs/press-kit.md) | [Статья на Хабре](docs/habr_article.md) | [Безопасность](SECURITY.md)

</div>

Управляйте телефоном Android из своего ИИ-агента. DroidPath выполняет известный маршрут одним вызовом инструмента, а не одним ходом LLM на каждое касание. Экран читается за 37.68 мс вместо 704.4 мс на скриншот, примерно в 18 раз быстрее, замерено на Pixel 10a ([docs/benchmarks.md](docs/benchmarks.md)). Работает через MCP внутри клиента Claude, Cursor или Gemini, за который вы уже платите, так что DroidPath не добавляет отдельного счёта за API; модельное потребление токенов намного ниже, чем в цикле со скриншотами ([docs/benchmarks.md](docs/benchmarks.md)).

<!-- Слот демо-видео: вставьте сюда URL вложения user-attachments, когда он появится. До этого миниатюра ниже ведёт на релизное видео. -->

[![Смотреть релизное видео DroidPath Stage 1 (60 с, 1080p60 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/thumbnail_16x9.png)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4)

**Релизное видео (60 fps H.264 + AAC):** [▶ Смотреть 60 с Master (16:9 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4) | [30 с Vertical (9:16 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_vertical_30s.mp4) | [15 с Teaser (9:16 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_teaser_15s.mp4) | [Субтитры (.srt)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1.srt) | [История изменений](CHANGELOG.md)

| | **DroidPath** | [mobile-mcp](https://github.com/mobile-next/mobile-mcp) | [Droidrun / Mobilerun](https://github.com/droidrun/droidrun) | [Maestro](https://github.com/mobile-dev-inc/Maestro) | [Appium](https://github.com/appium/appium) |
|---|---|---|---|---|---|
| iOS | Нет | Симулятор и реальное устройство | Реальное устройство и симулятор | Симулятор; «Physical iOS devices are not yet supported» | Да, через драйверы вроде `xcuitest` |
| Нужен ПК | Да, либо APK Companion на телефоне | Да (Node.js 20+, SDK-инструменты платформы) | Работает на вашей машине с `adb`; есть облако | Да (Java 17+) | Серверный процесс на хосте |
| Чем читает экран | Дерево доступности; JPEG только по запросу | Снимки доступности, скриншоты как альтернатива | Дерево доступности плюс скриншоты | Слой доступности | WebDriver; формат для LLM не проверено |
| Цена на токены | Только модель ([docs/benchmarks.md](docs/benchmarks.md)) | Не проверено (в README нет цифр) | Не проверено | Не проверено | Не проверено |
| Лицензия | MIT | Apache-2.0 | MIT | Apache-2.0 | Apache-2.0 |

Полная таблица с источниками: [docs/comparison.md](docs/comparison.md).

**Безопасность простыми словами.** Начните в режиме Approval Mode, где вы подтверждаете каждый вызов инструмента в своём MCP-клиенте. Переходите в Autopilot, где клиент сам подтверждает обычные вызовы, когда доверяете сценарию. Это настройки MCP-клиента, а не переключатель DroidPath. В обоих режимах навигация, исследование, нажатия, долгие нажатия и слайдеры останавливаются с `requires_confirmation` на платежах, переводах, отправках и удалениях, в том числе по координатам. `confirmed: true` пропускает действие после согласия человека. На экранах `FLAG_SECURE` эти инструменты, а также ожидание, свайпы, ввод текста и клавиши останавливаются с `secure_screen_active`, скриншоты заблокированы. «Домой», «Назад», громкость и питание там работают. Ограничения: боковые свайпы с опасной метки (slide to pay) и ENTER, SPACE, DPAD_CENTER или `press_enter` при кнопке Send или Pay на экране тоже останавливаются до `confirmed: true`; координаты нельзя оценить без свежего дерева доступности, кнопки без подписи не распознать, а опасные слова известны только на английском и русском.

## Установка

```bash
# 1. npm CLI: разворачивает демон Shadow DOM по adb и пишет конфиги MCP-клиентов
npx -y droidpath start --configure
npx -y droidpath doctor          # проверяет adb, устройство, демон, MCP-бинарник и конфиги
```

> npm-пакет не содержит нативный сервер `droidpath-mcp`: он использует найденный в `~/.droidpath/bin` или в `PATH`, куда его кладёт установщик ниже.

```bash
# 2. Нативный установщик: Rust MCP-сервер + Kotlin-демон на устройстве + авто-настройка Cursor / Claude / Gemini / Antigravity
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

Установщик скачивает релизные бинарники и проверяет SHA-256, но вы всё равно передаёте скрипт в shell: сначала [прочитайте `scripts/install.sh`](scripts/install.sh). Для тех, кому не нужен компьютер или код, есть страница [DroidPath для всех](docs/for-everyone.md).

> **Windows PowerShell:** `$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex`

Python SDK (PyPI): `pip install droidpath`

### Требования

`adb` на компьютере (`brew install android-platform-tools` / `winget install Google.PlatformTools` / `sudo apt install adb`) и устройство Android 8.0+ с отладкой по USB или Wi-Fi. Root не нужен. Чтобы работать без ПК, используйте **APK Companion** (arm64): он запускает демон на самом телефоне (см. [Android-приложение Companion](#android-приложение-companion-standalone-режим)).



## Что входит

*Shadow DOM стриминг, Персистентный A\* символьный UI-роутер, 15 MCP-инструментов (15 в релизе 2.6.0) и Python SDK, Anthropic Computer-Use адаптер, Self-hosted WebSocket Cloud Relay, Standalone Companion APK + локальный JNI A\**

Построен на кроссплатформенном Rust (`droidpath-core`) без JVM, компактном нативном MCP CLI (`droidpath-mcp`, ~2 МБ), Tauri v2 Desktop HUD со встроенным зеркалом экрана (Windows, Linux Wayland/X11, macOS) и нативных установщиках в 1 клик с проверкой SHA-256 (`install.sh` / `install.ps1`). Формат `~/.droidpath/shadow_graph.json` совместим с нативным macOS-приложением [**AndOnMac**](https://github.com/V0val0x/AndOnMac).

> **Версии и инструменты.** В релизе **2.6.0** доступны **15 MCP-инструментов** (см. [список инструментов](#стандартизированный-набор-инструментов-15-в-релизе-260)).

---

## Почему DroidPath

Цикл с Vision-Language моделью (VLM), который делает скриншот после каждого касания, в модельном сравнении ниже требует 4.2 вызова LLM и 7 673 токена на задачу; тёплый маршрут A\* требует 1 вызов и 39 токенов. Это replay-модель, а не замер с живой LLM.

**DroidPath — слой исполнения для автономных ИИ-агентов:**

- **Многошаговая маршрутизация без обращений к LLM (Layer 3 A\*):** стримит живые инкрементальные диффы дерева доступности (`Shadow DOM`) из Kotlin-демона на устройстве по loopback TCP, собирает экраны в персистентный Spatial Graph (`shadow_graph.json`) и выполняет многоэкранные сценарии локально в Rust: **1 вызов LLM вместо 4–10**.
- **Готовые схемы для агентов (OpenAI, Anthropic, MCP):** JSON-схемы function calling через CLI (`droidpath-mcp schemas`), по HTTP (`GET /schemas/openai.json`, `/schemas/anthropic.json`, `/schemas/mcp.json`) или статическими файлами в [`schemas/`](./schemas/): собственные парсеры не нужны.
- **Опциональный гибрид «дерево UI + картинка»:** `include_vision: true` в `android_get_ui_tree` возвращает структурированное дерево и сжатый JPEG (мультимодальный MCP-контент `text` + `image`). По умолчанию выключено и жёстко заблокировано на экранах `FLAG_SECURE`.
- **Самокорректирующаяся обратная связь:** если элемент не найден или маршрут отклонился, DroidPath возвращает не голое `"Error"`, а структурированную PII-очищенную телеметрию (`screen_delta`, новые узлы, ранжированные `closest_candidates`, `suggested_next_actions`).
- **Вариация ввода для QA (`natural_timing`, `timing_seed`):** выключена по умолчанию; меняет точку касания, длительность нажатия, путь свайпа и темп ввода, чтобы проверять цели касания, обработку жестов и текстовые поля. Верните полученный seed, чтобы повторить упавший прогон.
- **Запасное зрение (`auto_vision_fallback`):** выключено по умолчанию; добавляет нумерованные рамки к скриншоту, когда размеченных узлов меньше 5 или было 2 промаха подряд. Никогда на защищённых экранах.
- **Официальный Python SDK (`droidpath`):** типизированный клиент без внешних зависимостей, переносимые макросы (`MacroStore`), SQLite-память `AgentMemory` + `DroidPathAgent`, CDP-мост `BrowserSession`, лимиты `UsageGuard`.
- **Anthropic Computer-Use адаптер (`droidpath[computer-use]`):** drop-in бэкенд для `computer_toolset_20260801` и `computer_20250124`: живое дерево UI + сжатый JPEG + проверки безопасности DroidPath.
- **Self-hosted WebSocket Cloud Relay (`droidpath-relay`, `--relay`):** исходящее WebSocket-соединение для устройств за NAT, раздельные токены устройства и клиента, без входящих портов и `adb forward`.
- **Headless Docker-Android флоты:** параллельные агенты в контейнерах без GUI: эфемерные порты демона (`--daemon-port 0`), маршрутизация `ADB_SERVER_SOCKET`, ожидание `sys.boot_completed`, корректное завершение по `SIGTERM`.
- **Безопасность и приватность по построению:** обязательное подтверждение человеком (`requires_confirmation`) для опасных действий (платежи, переводы, удаление), остановка на `FLAG_SECURE` в навигации, explore, wait и прямом вводе с блокировкой скриншотов, маскирование паролей на устройстве, очистка номеров карт (Луна) и OTP до хеширования и записи.

---

## Сводка бенчмарков

Все числа ниже взяты из сырого лога [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json) (`node scripts/benchmark_agentic.mjs --mode live --json`, скомпилированный `target/release/droidpath-mcp`, Google Pixel 10a, Android 17, корневой экран `com.android.settings`, 59 живых UI-узлов), если не назван другой лог. У каждого числа указана методика; две методики задержки определены в [docs/benchmarks.md](docs/benchmarks.md#two-named-latency-methods).

**Измерено на реальном устройстве (полный RPC-запрос с хоста):**
- **`android_get_ui_tree`:** **`37.68 мс`** в установившемся режиме (`65.40 мс` первый вызов, включая подключение) против **`2 504.7 мс`** у `adb uiautomator dump` в том же запуске: примерно в 66× быстрее в установившемся режиме и в 38× на первом вызове. Размер: `11 692 байт` против `29 357 байт` XML. Лог: [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json).
- **Сквозная живая навигация (`Display`, `Battery`, `About phone`):** `100%` (3/3), в среднем `601 мс` при холодном старте (гидрация Seed Graph) и `563 мс` на тёплом A\*. Лог: [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json).
- **Гибридное зрение (`include_vision: true`, JPEG 540×1212, q45, дерево на 59 узлов):** `826.45 мс`, JPEG `38 742 байт` против `704.4 мс`, PNG `230 246 байт` у `adb exec-out screencap -p` (картинка в 5.9× меньше, но PNG из `screencap` даёт только картинку, без дерева UI, и тут он быстрее). Лог: [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json).

**Чтение из локального кэша (агент этого не видит):** чтение кэша Shadow DOM внутри процесса на 59 узлах, включая JSON-сериализацию, без устройства, TCP и RPC: медиана 0.04 мс, p95 0.05 мс на Apple Silicon macOS за 20 000 итераций ([лог](benchmarks/logs/shadow_cache_read_2026-12-14.json), [методика](docs/benchmarks.md#two-named-latency-methods)).

**Модель, а не замер с живой LLM** (replay на mock-демоне плюс модель стоимости `$3.00 / 1M` входных токенов; токены и время задач у двух базовых вариантов это оценки):

| Архитектура | Вызовов LLM / задачу | Токенов / задачу | Модельное время / задачу | Оценка стоимости / 1 000 задач | Источник |
|---|---:|---:|---:|---:|---|
| **DroidPath (Shadow DOM + A\* роутер)** | 1 | 39 (тёплый A\*) / ~1 135 (mock-дерево на 60 узлов) / 2 923 (живое дерево на 59 узлов) | 465 мс (563 мс на живом тёплом запуске) | $0.12 | [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json) |
| **Pure Vision (скриншоты + VLM)** | 4.2 | 7 673 | 9 954 мс | $23.02 (в 192× больше модельной цифры DroidPath) | [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json) |
| **Appium / `uiautomator` XML** | 4.2 | 29 400 | 8 946 мс | $88.20 (в 735× больше модельной цифры DroidPath) | [`benchmarks/logs/agentic_live_2026-12-08.json`](benchmarks/logs/agentic_live_2026-12-08.json) |

Отношения 192× и 735× это отношения модельных стоимостей, а не измеренная экономия. Живой успех (3/3) относится только к навигационному набору DroidPath; базовые варианты вживую не запускались.

**Computer-Use:** воспроизводимый 5-задачный бенчмарк адаптера (mock Android daemon, scripted oracle, не живое устройство и не живая LLM) описан с таблицей результатов в [docs/computer-use.md](docs/computer-use.md); запускается скриптом `packages/droidpath-sdk-python/benchmarks/compare_computer_use.py`. Файла лога в `benchmarks/` у него пока нет, поэтому числа здесь не приводятся.

**Нулевая стоимость и AndroidWorld:** набор без ключей (`benchmarks/free/free_bench.py`, лог `benchmarks/free/logs/free_results.json`) честно перечисляет свои провалы в [docs/benchmarks.md](docs/benchmarks.md). Первый пилот AndroidWorld (`benchmarks/androidworld/RESULTS_2026-12-08.md`) пока не годится как число для DroidPath: ветка DroidPath набрала 0/20 по причинам harness, которые ещё разбираются.

Полная методология и команды воспроизведения: [**docs/benchmarks.md**](docs/benchmarks.md). Любое число без пути к логу следует считать недоказанным.

---

## Быстрый старт (установка в 1 клик)

**Требования:** Android 8.0+ (API 26+) с отладкой по USB или Wi-Fi (root не нужен; необязательный APK Companion включает standalone-режим) и `adb` (`brew install android-platform-tools` / `winget install Google.PlatformTools` / `sudo apt install adb`).

### Вариант A: нативные установщики (рекомендуется, Node.js не нужен)

Скрипты скачивают нативный `droidpath-mcp` и `android-daemon.jar` из [GitHub Releases](https://github.com/V0val0x/DroidPath/releases), проверяют **SHA-256** по `checksums.txt` в режиме fail-closed, разворачивают демон по ADB и настраивают MCP-клиенты (`cursor`, `claude`, `gemini`, `antigravity` или `all`). Бинарники релиза собираются для macOS, Linux и Windows (x86_64 и ARM64).

**macOS и Linux:**
```bash
# Установка и авто-настройка Cursor, Claude Desktop, Gemini CLI и Antigravity:
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all

# Если устройство уже подключено, сразу разверните демон:
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

Сначала прочитайте скрипт: [`scripts/install.sh`](scripts/install.sh) — ровно тот файл, который скачивает и запускает эта команда.

**Windows (PowerShell):**
```powershell
# Установка droidpath-mcp.exe + android-daemon.jar, ~/.droidpath/bin добавляется в User PATH:
$env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex

# С разворачиванием демона на подключённом устройстве:
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex

# Или из локального клона:
.\scripts\install.ps1 -ConfigureMcp all -Deploy
```

После установки `droidpath-mcp` лежит в `~/.droidpath/bin/droidpath-mcp` (Windows: `%USERPROFILE%\.droidpath\bin\droidpath-mcp.exe`) рядом с `~/.droidpath/share/android-daemon.jar`:

```bash
droidpath-mcp doctor                        # Диагностика ADB, устройств, daemon JAR и Spatial Graph
droidpath-mcp deploy                        # SHA-256 adb push + adb forward + запуск app_process
droidpath-mcp --stdio                       # MCP по stdio (Claude, Cursor, Gemini CLI)
droidpath-mcp --http --port 8766            # Loopback HTTP/SSE + API /schemas/*
droidpath-mcp schemas --format openai       # Схема function calling для OpenAI (также anthropic, mcp)
```

> **Установщики Desktop HUD:** сборки Tauri v2 Desktop HUD (`.dmg`, `.deb`, `.AppImage`, `.msi`, `.exe`) прикладываются к каждому [GitHub Release](https://github.com/V0val0x/DroidPath/releases) с контрольными суммами в `checksums.txt`.

### Вариант B: готовые MCP-конфиги для клиентов

#### Claude Desktop и Cursor (`stdio`)
- **Claude Desktop:** `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS), `%APPDATA%\Claude\claude_desktop_config.json` (Windows), `~/.config/Claude/claude_desktop_config.json` (Linux)
- **Cursor:** `~/.cursor/mcp.json`

```json
{
  "mcpServers": {
    "droidpath": {
      "command": "/Users/<you>/.droidpath/bin/droidpath-mcp",
      "args": ["--stdio", "--daemon-jar", "/Users/<you>/.droidpath/share/android-daemon.jar"]
    }
  }
}
```
> На **Windows** укажите `"command": "C:\\Users\\<you>\\.droidpath\\bin\\droidpath-mcp.exe"` и путь `C:\\Users\\<you>\\.droidpath\\share\\android-daemon.jar`. Если `~/.droidpath/bin` в `PATH`, достаточно `"command": "droidpath-mcp"` и `"args": ["--stdio"]`: сервер сам найдёт `../share/android-daemon.jar`.

#### Claude Code
```bash
claude mcp add droidpath -- ~/.droidpath/bin/droidpath-mcp --stdio --daemon-jar ~/.droidpath/share/android-daemon.jar
```

#### VS Code / GitHub Copilot (`.vscode/mcp.json`)
```json
{
  "servers": {
    "droidpath": {
      "type": "stdio",
      "command": "droidpath-mcp",
      "args": ["--stdio"]
    }
  }
}
```

#### Gemini CLI (`~/.gemini/settings.json`) и Antigravity (`~/.gemini/antigravity/mcp_config.json`)
```json
{
  "mcpServers": {
    "droidpath": {
      "command": "droidpath-mcp",
      "args": ["--stdio"]
    }
  }
}
```

#### LM Studio / OpenWebUI / MCP Inspector / локальные модели (loopback HTTP + SSE)
```bash
droidpath-mcp --http --port 8766
# Опциональная Bearer-авторизация: droidpath-mcp --http --port 8766 --auth-token "<секрет>"
```
```json
{
  "mcpServers": {
    "droidpath": {
      "url": "http://127.0.0.1:8766/sse"
    }
  }
}
```
> Слушает строго `127.0.0.1`, проверяет loopback `Origin`/`Host` (RFC 6454) и `Content-Length`.

### Вариант C: Node.js CLI (`packages/droidpath-cli`, из локального клона)

Node.js CLI добавляет идемпотентную установку правил для агентов (`.cursorrules`, `CLAUDE.md`, `GEMINI.md`, `.agent/rules/droidpath.md`), экспорт схем OpenAI tools и компактный промпт для локальных моделей.

> **Примечание:** пакет `droidpath` ещё не опубликован в npm, поэтому запускайте CLI из клона или через `npm link`. Шаги публикации в npm и MCP Registry описаны в [docs/distribution/publishing.md](docs/distribution/publishing.md).

```bash
git clone https://github.com/V0val0x/DroidPath.git
cd DroidPath

# Напрямую из клона:
node packages/droidpath-cli/bin/droidpath.mjs start --configure
node packages/droidpath-cli/bin/droidpath.mjs doctor

# Или глобальная привязка:
npm --prefix packages/droidpath-cli link
droidpath init --client all       # Cursor, Claude, Gemini CLI, Antigravity, LM Studio, Local AI + правила агента
droidpath rules --format local    # Компактный промпт для локальных LLM (или --format openai)
droidpath daemon deploy           # SHA-256 adb push + adb forward + app_process
droidpath mcp --stdio             # Нативный Rust MCP-сервер с авто-деплоем демона
```

---

## Python SDK (`droidpath`)

Официальный SDK без внешних зависимостей оборачивает MCP-инструменты типизированными методами (15 в релизе 2.6.0), добавляет переносимые макросы, SQLite-память агента и мост Chrome DevTools:

```bash
pip install droidpath
```

```python
from droidpath import DroidPathClient

with DroidPathClient() as client:
    result = client.navigate_to_node("Night Light", auto_explore=True)
    print(result.status, result.data)
```

- **Переносимые макросы (`client.recording`, `MacroStore`, `client.run_macro`):** запись версионируемых сценариев с параметрами `${parameter}` и воспроизведение через MCP или `--relay` с автоматической остановкой, когда инструмент возвращает `requires_confirmation` или `secure_screen_active`.
- **Память агента и цикл планирования (`AgentMemory`, `DroidPathAgent`):** SQLite-память эпизодов и фактов с поиском по ключевым словам + `RulePlanner`, `ScriptedPlanner` или опциональный `AnthropicPlanner`.
- **Мост браузера (`BrowserSession`):** клиент Chrome DevTools Protocol для текста страницы, координат элементов, кликов и дерева доступности с автоочисткой `adb forward`.
- **Лицензии и учёт использования (`UsageGuard`):** тарифы `free` / `pro` / `team`, HMAC-подписанные офлайн-ключи и дневные лимиты.
- **Медиа-фикстуры (`push_media`, `cleanup_media`):** копируют изображение или видео в галерею устройства, затем удаляют их.
- **Проверка здоровья (`check_health`, `ensure_healthy`):** один раз читают живой экран или повторяют с задержкой и перезапускают умерший сервер между долгими задачами.
- **Экспорт теста без модели (`export_test`, `npx droidpath export-test`):** превращает записанный макрос в автономный pytest-файл; команде npm нужны Python и пакет `droidpath`.
- **Готовые рецепты (`recipes/`):** шесть версионированных макросов для частых сценариев, включая два human-in-the-loop рецепта, которые останавливаются на опасном шаге.

Полное руководство: [packages/droidpath-sdk-python/README.md](packages/droidpath-sdk-python/README.md).

## Android-приложение Companion (standalone-режим)

Необязательный APK Companion запускает DroidPath целиком на телефоне. В standalone-режиме Android `AccessibilityService` поднимает тот же NDJSON-протокол демона на `127.0.0.1:27289`, а Rust A\* роутер через JNI (`crates/droidpath-android`) работает прямо на устройстве, поэтому не нужны ни компьютер, ни Shizuku. Если доступен Shizuku, приложение может запускать существующий демон с shell-правами, а Developer mode показывает relay URL, токены и QR-код для `droidpath-mcp --relay`.

- Без root и без компьютера в standalone-режиме (`AccessibilityService` + локальный Rust A\* через JNI).
- Онбординг, сохранённые рецепты (например Night Light), запись касаний в рецепты, расписания, живое дерево экрана, история запусков, интерфейс на русском и английском.
- Подписи, похожие на опасные или финансовые действия, блокируются до явного подтверждения; каждый шаг пишется в локальный audit log.
- Проверено на Pixel 10a (Android 17): рецепт Night Light выполняется из приложения без запущенного Shizuku-демона.
- Без аккаунтов и аналитики: см. [политику приватности](docs/PRIVACY.md).

Каналы получения (из [docs/for-everyone.md](docs/for-everyone.md)): GitHub Releases (APK должен быть подписан; файл `droidpath-companion-unsigned.apk` установить нельзя), Obtainium (настроен, в самом приложении Obtainium пока не проверен), F-Droid (пока нет), Google Play (не планируется, см. ADR-003). Подробности: [docs/companion/distribution.md](docs/companion/distribution.md). Приложение собирается только под arm64.

<div align="center">

![DroidPath Companion](assets/companion.png)

</div>

Исходники: [`android-app/`](android-app) | Архитектура: [ADR-001](docs/adr/ADR-001-droidpath-companion-architecture.md) | План: [docs/companion/roadmap.md](docs/companion/roadmap.md)

## Anthropic Computer-Use адаптер (`droidpath[computer-use]`)

Drop-in бэкенд для [Anthropic computer-use](https://docs.anthropic.com/en/docs/build-with-claude/computer-use), поддерживающий `computer_toolset_20260801` и `computer_20250124`: сжатые JPEG вместе со структурированным деревом UI и шлюзами безопасности DroidPath. Начиная с 2.5.1 адаптер входит в Python SDK, отдельный пакет `droidpath-computer-use` не нужен:

```bash
pip install "droidpath[computer-use]"
```

```python
from droidpath import DroidPathClient
from droidpath_computer_use import ComputerUseAdapter

with DroidPathClient(deploy=True) as client:
    adapter = ComputerUseAdapter(client)
    state = adapter.screen_state()
    tools = [adapter.toolset_definition()]  # computer_toolset_20260801
    # Передайте state.content_blocks() модели, затем выполните:
    result = adapter.execute_tool_use(tool_use_block)
```

Соответствие действий, результаты и воспроизведение бенчмарка: [docs/computer-use.md](docs/computer-use.md).

## Cloud Relay (устройства за NAT)

Управление Android-устройствами за NAT по исходящему WebSocket, без входящих портов и `adb forward`:

```bash
# 1. Поднимите droidpath-relay через docker-compose
cp deploy/relay/.env.example deploy/relay/.env   # задайте раздельные токены устройства и клиента
docker compose --env-file deploy/relay/.env -f deploy/relay/docker-compose.yml up --build

# 2. Запустите демон на устройстве с исходящим relay-мостом
app_process / com.shadowgraph.daemon.DaemonMain \
  --port 27189 --relay wss://relay.example.com --device-id pixel-8 --relay-token "$DROIDPATH_RELAY_DEVICE_TOKEN"
```

```python
from droidpath import DroidPathClient

with DroidPathClient(
    relay_url="wss://relay.example.com",
    relay_token="<client token>",
    relay_device_id="pixel-8",
) as client:
    print(client.navigate_to_node("Display > Night Light", auto_explore=True).status)
```

Мост для CLI: `droidpath-mcp --stdio --relay wss://relay.example.com --device-id pixel-8 --relay-token "$DROIDPATH_RELAY_CLIENT_TOKEN"`.
*(Текущие ограничения в relay-only режиме: `BrowserSession`, `android_get_screen_info`, `android_open_url` и `android_launch_app` требуют локальный `adb` и недоступны. `android_type_text` с 2.5.1 работает через команду `type_text` протокола демона; старый демон отклоняет её с `unknown_cmd:type_text`.)* Развёртывание и TLS: [**docs/relay.md**](docs/relay.md).

## Интеграции с агентными фреймворками

### LangChain (`langchain-mcp-adapters`)
```python
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.prebuilt import create_react_agent

async with MultiServerMCPClient({
    "droidpath": {"command": "droidpath-mcp", "args": ["--stdio"], "transport": "stdio"}
}) as client:
    agent = create_react_agent("anthropic:claude-3-7-sonnet-latest", client.get_tools())
    await agent.ainvoke({"messages": [("user", "Open Display settings and enable Night Light.")]})
```

### CrewAI (`MCPServerAdapter`)
```python
from crewai import Agent, Task, Crew
from crewai_tools import MCPServerAdapter
from mcp import StdioServerParameters

with MCPServerAdapter(StdioServerParameters(command="droidpath-mcp", args=["--stdio"])) as tools:
    operator = Agent(role="Android Operator", goal="Execute Android workflows", backstory="...", tools=tools)
    task = Task(description="Navigate to Battery Saver via android_navigate_to_node(auto_explore=true).", expected_output="Arrival JSON", agent=operator)
    Crew(agents=[operator], tasks=[task]).kickoff()
```

### OpenAI и Anthropic SDK (схемы без парсеров)
```bash
# Экспорт статических JSON-схем или live-выдача с http://127.0.0.1:8766/schemas/*
droidpath-mcp schemas --format openai    > openai-tools.json
droidpath-mcp schemas --format anthropic > anthropic-tools.json
```

Полные примеры на Python/TypeScript (**OpenAI SDK**, **Anthropic SDK с опциональным гибридным зрением**, **LangChain**, **CrewAI**, **MCP**, самокорректирующаяся обратная связь): [**docs/integrations.md**](docs/integrations.md).

---

## Headless Docker-Android флоты

Параллельные автономные Android-агенты без GUI и VNC:

```bash
export DROIDPATH_AUTH_TOKEN="local-dev-token"
docker compose -f docker-compose.headless.yml up --build -d
```

- Эфемерные порты (`--daemon-port 0`) исключают коллизии TCP между параллельными воркерами.
- `DROIDPATH_HEADLESS=1` ждёт `sys.boot_completed=1` и включает повторы `UiAutomation` с экспоненциальной задержкой.
- `ADB_SERVER_SOCKET` маршрутизирует ADB между Docker-сетями или к ADB-серверу хоста.

Масштабирование флота и рецепты для macOS/CI: [**docs/headless-docker.md**](docs/headless-docker.md).

---

## Стандартизированный набор инструментов (15 в релизе 2.6.0)

Релиз **2.6.0** содержит **15 инструментов**. Набор одинаков в MCP (`tools/list`), OpenAI (`schemas/openai-tools.json`) и Anthropic (`schemas/anthropic-tools.json`):

| Инструмент | Роль |
|---|---|
| `android_navigate_to_node` | Основной многошаговый A\* роутер по графу (`auto_explore: true` переходит на живой поиск, если маршрута нет). |
| `android_explore_and_click` | Семантический поиск по живому Shadow DOM + ограниченный автоскролл + запись рёбер графа. |
| `android_get_ui_tree` | Компактное живое дерево UI + опциональный гибридный JPEG (`include_vision: true`, заблокирован на `FLAG_SECURE`). |
| `android_graph_stats` | Телеметрия Spatial Graph только для чтения (вершины, рёбра, активный хеш, состояние демона). |
| `android_list_devices` | Список подключённых USB, Wi-Fi и эмуляторных ADB-целей. |
| `android_tap_element` | Тап по координатам или селектору; при промахе возвращает структурированный `feedback`. |
| `android_swipe` | Свайп / перетаскивание через демон без fling с записью в граф. |
| `android_type_text` | Ввод ASCII и Unicode (безопасное квотирование / вставка через буфер) + опциональный ENTER. |
| `android_keyevent` | Системные и аппаратные кнопки (`HOME`, `BACK`, `ENTER`, `APP_SWITCH` и др.). |
| `android_launch_app` | Открывает установленное приложение по имени пакета и возвращает окно переднего плана (опасные пакеты требуют подтверждения). |
| `android_wait_for` | Ждёт появления или исчезновения текста или content-desc, чтобы агент проверял смену экрана, а не предполагал её. |
| `android_set_slider` | Выставляет ползунок (яркость, громкость) на точную долю; обычный свайп не попадает надёжно. |
| `android_long_press` | Долгое нажатие на узел по метке или по координатам x/y, `duration_ms` (по умолчанию 600): контекстные меню, ручки перетаскивания. |
| `android_open_url` | Открывает веб-ссылку или deep link (https, market://, geo:, tel:, mailto: или схему приложения) через VIEW intent. URL с `file:`, `content:`, `javascript:`, `intent:` и `data:` отклоняются; ссылки вроде оформления заказа требуют подтверждения. Нужен `adb`. |
| `android_get_screen_info` | Размер экрана, плотность, поворот и ориентация (только чтение). Нужен `adb`. |

---

## Trace & replay (просмотр сессии)

Запишите каждый вызов инструмента за сессию и откройте запись как HTML-отчёт:

```bash
droidpath-mcp --trace ~/.droidpath/traces          # или переменная DROIDPATH_TRACE_DIR
droidpath-mcp trace view ~/.droidpath/traces/trace-<время>-<id>.jsonl [--out report.html]
```

- `--trace <dir>` пишет по одному файлу `trace-<время UTC>-<id>.jsonl` на запуск сервера и выводит путь в stderr. `DROIDPATH_TRACE_DIR` служит только значением по умолчанию: `--trace` приоритетнее, пустое значение игнорируется. На Unix файл создаётся с правами `0600`.
- В каждой строке: имя инструмента, аргументы, длительность, признак ошибки, хеш экрана до и после, до пяти подписей с экрана и превью результата (не более 2000 символов).
- Вводимый текст не сохраняется: для `android_type_text` аргументы заменяются на `***`, результат заменяется сводкой, подписи экрана не записываются. Текст, введённый ранее в сессии (3 символа и больше), вычищается из последующих подписей, превью и аргументов, а все строки проходят через `redact_pii` (номера карт, OTP-коды).
- Остальные подписи на экране и результаты инструментов (названия приложений, сообщения, адреса) сохраняются как есть после этой обработки. Проверьте трейс, прежде чем прикладывать его к публичному issue.
- Сбой записи трейса не ломает вызов инструмента: ошибка попадает только в stderr.
- `trace view` создаёт один самодостаточный HTML-файл (встроенный CSS, без JavaScript и внешних ресурсов): число вызовов, ошибки, суммарное время инструментов, смены экрана и таблица всех вызовов. Без `--out` отчёт лежит рядом с трейсом с расширением `.html`. Перезаписать сам файл трейса команда отказывается, отчёт тоже создаётся с правами `0600` на Unix. Битые строки пропускаются и учитываются в отчёте.

«Просмотр» здесь значит чтение записанной сессии; `trace view` не выполняет вызовы заново.

---

## DroidPath и другие инструменты

Полное сравнение с источниками: [docs/comparison.md](docs/comparison.md).

**Если нужен iOS, берите другой инструмент:** в README mobile-mcp, Droidrun и Appium заявлена поддержка iOS, а DroidPath её не поддерживает. Для повторяемых тестовых наборов, а не агентов, созданы Maestro и Appium.

---

## Архитектура

```
┌────────────────────────────────────────────────────────────────────────────┐
│  ИИ-агенты, Python SDK (droidpath), Computer-Use адаптер, Claude/OpenAI    │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │ MCP (stdio / HTTP+SSE) + /schemas/*.json
                                ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  droidpath-mcp и droidpath-core (нативный Rust, без JVM, ~2 МБ)            │
│  • Layer 3: A* роутер по Spatial Graph, персистентный shadow_graph.json    │
│  • Самокорректирующаяся обратная связь (дельта + PII-очищенный рейтинг)    │
│  • Шлюз HITL и остановка на FLAG_SECURE (навигация/explore/wait и ввод)    │
└───────────┬──────────────────────────────────────────┬─────────────────────┘
            │ Loopback TCP NDJSON (:27189 или :0)      │ --relay (исходящий WSS)
            ▼                                          ▼
┌───────────────────────────────┐      ┌─────────────────────────────────────┐
│  Локальный USB / Wi-Fi ADB    │      │  droidpath-relay (брокер для NAT)   │
└───────────┬───────────────────┘      └───────────────┬─────────────────────┘
            │                                          │ Исходящий WebSocket
            ▼                                          ▼
┌────────────────────────────────────────────────────────────────────────────┐
│  android-daemon.jar (app_process), Companion APK (standalone + JNI A*)     │
│  • Событийный Shadow DOM из UiAutomation / AccessibilityService (push)     │
│  • Нативный ввод без fling и опциональный сжатый гибридный JPEG            │
└────────────────────────────────────────────────────────────────────────────┘
```

1. **Layer 1: Kotlin Shadow DOM демон (`android-daemon/`).** Единый single-DEX JAR, запускается через `app_process` без установки APK. Выполняет нативный ввод `tap` / `swipe` / `keyevent` через `UiAutomation` по loopback TCP (с запасным путём через `adb`). Привязывает сокет строго к `127.0.0.1`, маскирует поля паролей в `***` до отправки, стримит полные снимки и инкрементальные NDJSON-диффы, привязывается к основному окну приложения под оверлеями `com.android.systemui` и шлёт события `SECURE_SCREEN_ACTIVE` / `SECURE_SCREEN_CLEARED` при `FLAG_SECURE` или биометрии.
2. **Layer 2: ядро на Rust (`crates/droidpath-core`).** FNV-1a 64-bit `ScreenLayoutHasher` очищает часы, даты, цены и прочие динамические токены, номера карт (алгоритм Луна, `<CARD>`) и контекстные OTP-коды (`<OTP>`), декоративные баннеры и системные уведомления. `SpatialGraphEngine` строит мультиграф с компактификацией по Жаккару, классифицирует опасные рёбра, деградирует и удаляет нестабильные рёбра; формат `shadow_graph.json` двусторонне совместим с Swift-приложением AndOnMac. **Seed Graph для Android Settings** (`SeedGraphCatalog`) поставляется предзаполненным: **20 вершин и 19 рёбер** без координат и PII, с EN/RU и cross-OEM алиасами. На новом телефоне `android_navigate_to_node` строит маршрут с первого запуска и по ходу **гидрирует** пройденные seed-вершины в реальные хеши, селекторы и координаты устройства (отключается через `DROIDPATH_DISABLE_SEED_GRAPH=1`).
3. **Layer 3: A\* роутер, MCP CLI (`crates/droidpath-mcp`) и Desktop HUD (`apps/droidpath-desktop`).** `AStarPathfinder` + `MacroExecutionEngine` с исследованием при холодном старте (`android_explore_and_click` / `auto_explore: true`), восстановлением с пропуском вперёд, размоткой стека экранов, поисковым скроллом, закрытием промо-попапов, смахиванием пуш-уведомлений, подтверждением опасных действий (`requires_confirmation` / `confirmed: true`) и остановкой на `FLAG_SECURE` в навигации, explore, wait и прямом вводе. Готовые правила для агентов (`.cursorrules`, `CLAUDE.md`, `GEMINI.md`, [docs/system_prompt.md](docs/system_prompt.md)) ставятся через `packages/droidpath-cli`, чтобы модели работали через Shadow DOM и не спамили `android_screenshot`. **Tauri v2 Desktop HUD** объединяет зеркало экрана, трёхцветный индикатор (красный: автономная работа, жёлтый: ожидание подтверждения HITL, синий: ожидание биометрии / `FLAG_SECURE`) и интерактивный инспектор графа.

Сравнение с другими стеками автоматизации Android (Appium, Maestro, `adb` + `uiautomator`, чистый computer-use на скриншотах): [docs/comparison.md](docs/comparison.md). DroidPath совместим по `shadow_graph.json` с нативным macOS-приложением [**AndOnMac**](https://github.com/V0val0x/AndOnMac).

---

## Безопасность, приватность и целостность релизов

Политика и порядок сообщений об уязвимостях: [SECURITY.md](SECURITY.md). Приватность: [docs/PRIVACY.md](docs/PRIVACY.md). Доступность: [ACCESSIBILITY.md](ACCESSIBILITY.md).

- **Zero-PII на устройстве и на диске:** поля паролей маскируются в `***` внутри `android-daemon` до стриминга; номера карт (проверка Луна) и OTP-коды заменяются на `<CARD>` / `<OTP>` до хеширования и записи в `shadow_graph.json`.
- **Строго loopback (`127.0.0.1`):** `android-daemon` и `droidpath-mcp --http` слушают только `127.0.0.1`, проверяют loopback `Origin`/`Host` (RFC 6454) и `Content-Length` (защита от DNS rebinding и CSRF) и поддерживают `Authorization: Bearer <token>`.
- **Обязательные шлюзы HITL и биометрии:** необратимые действия (`Pay`, `Buy`, `Transfer`, `Send`, `Delete`, `Factory Reset`) останавливаются со статусом `requires_confirmation` до явного `confirmed: true`, а на экранах `FLAG_SECURE` / биометрии `android_navigate_to_node`, `android_explore_and_click` и `android_wait_for` останавливаются с `secure_screen_active`; скриншоты и гибридное зрение там жёстко заблокированы, инструменты прямого ввода (`android_tap_element`, `android_long_press`, `android_set_slider`, `android_swipe`, `android_type_text`, `android_keyevent`) тоже останавливаются с `secure_screen_active`, а безопасные клавиши Home, Back, громкость, питание, недавние и пробуждение продолжают работать.
- **Проверка SHA-256 релизов:** каждый GitHub Release публикует `checksums.txt`; `install.sh`, `install.ps1` и `packages/droidpath-cli` проверяют SHA-256 в режиме fail-closed.

---

## Сборка и тесты из исходников

Требования: Rust (`stable`), `adb`, Node.js 18+ (CLI и фронтенд Tauri), JDK 17 (только для пересборки `android-daemon.jar`).

```bash
git clone https://github.com/V0val0x/DroidPath.git
cd DroidPath

# Rust ядро, MCP-сервер и Cloud Relay
cargo test -p droidpath-core -p droidpath-mcp -p droidpath-relay
cargo clippy -p droidpath-core -p droidpath-mcp -p droidpath-relay --all-targets -- -D warnings
cargo build --release -p droidpath-mcp

# Kotlin-демон (тесты + single-DEX android-daemon.jar)
./android-daemon/scripts/build-dex.sh
node packages/droidpath-cli/scripts/sync-daemon.mjs

# Python SDK и Computer-Use адаптер
pytest packages/droidpath-sdk-python/tests -q
python packages/droidpath-sdk-python/benchmarks/compare_computer_use.py

# Node CLI
node --test packages/droidpath-cli/test/cli.test.mjs

# Воспроизводимый бенчмарк на устройстве
node scripts/benchmark_agentic.mjs

# Desktop HUD (Tauri v2)
cd apps/droidpath-desktop && npm install && npm run tauri dev   # или: npm run tauri build
```

---

## Документация и распространение

- [docs/for-everyone.md](docs/for-everyone.md): путь для тех, кто не разработчик (Companion, MCP-сервер или SDK).
- [docs/distribution/directories.md](docs/distribution/directories.md): готовые тексты для каталогов и анонсов; все числа привязаны к закоммиченным логам. Отправку выполняет владелец проекта.
- [docs/distribution/publishing.md](docs/distribution/publishing.md): чек-лист публикации в npm и MCP Registry (требует аккаунтов владельца, ещё не выполнялся).
- [docs/press-kit.md](docs/press-kit.md) | [REGISTRY_LISTING.md](REGISTRY_LISTING.md) | [docs/getting-started.md](docs/getting-started.md) | [docs/compatibility.md](docs/compatibility.md)

## Сообщество и лицензия

- [Руководство контрибьютора](CONTRIBUTING.md) | [Кодекс поведения](CODE_OF_CONDUCT.md) | [Политика безопасности](SECURITY.md) | [Доступность](ACCESSIBILITY.md)
- Лицензия [MIT](LICENSE) © 2026 Kirill Zaitsev.
