# DroidPath

<div align="center">

### Субмиллисекундная инфраструктура и API для автономных Android ИИ-агентов

*Shadow DOM стриминг · Персистентный A\* символьный UI-роутер · 9 MCP-инструментов и Python SDK · Anthropic Computer-Use адаптер · WebSocket Cloud Relay · Standalone Companion APK + локальный JNI A\**

[![PyPI](https://img.shields.io/pypi/v/droidpath?color=brightgreen&label=PyPI)](https://pypi.org/project/droidpath/)
[![GitHub Release](https://img.shields.io/github/v/release/V0val0x/DroidPath?color=brightgreen)](https://github.com/V0val0x/DroidPath/releases)
[![CI](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/ci.yml)
[![CodeQL](https://github.com/V0val0x/DroidPath/actions/workflows/codeql.yml/badge.svg)](https://github.com/V0val0x/DroidPath/actions/workflows/codeql.yml)
[![V0val0x/DroidPath MCP server](https://glama.ai/mcp/servers/V0val0x/DroidPath/badges/score.svg)](https://glama.ai/mcp/servers/V0val0x/DroidPath)
[![Platforms: Windows · Linux · macOS · Android](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS%20%7C%20Android-blue.svg)](https://github.com/V0val0x/DroidPath)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)

[English Version](README.md) · **Русская версия** · [Landing Page](https://v0val0x.github.io/DroidPath/) · [Релизное видео](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4) · [Python SDK](packages/droidpath-sdk-python/README.md) · [Computer-Use Adapter](packages/computer-use-adapter/README.md) · [Интеграции](docs/integrations.md) · [Бенчмарки](docs/benchmarks.md) · [Сравнение](docs/comparison.md) · [Cloud Relay](docs/relay.md) · [Статья на Хабре](docs/habr_article.md) · [Безопасность](SECURITY.md)

[![Смотреть релизное видео DroidPath Stage 1 (60 с, 1080p60 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/thumbnail_16x9.png)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4)

**Релизное видео (60 fps H.264 + AAC):** [▶ Смотреть 60 с Master (16:9 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_master_60s.mp4) · [30 с Vertical (9:16 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_vertical_30s.mp4) · [15 с Teaser (9:16 MP4)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1_teaser_15s.mp4) · [Субтитры (.srt)](https://github.com/V0val0x/DroidPath/releases/download/v2.5.0/droidpath_stage1.srt) · [История изменений](CHANGELOG.md)

<details>
<summary>Встроенное демо в движении (GIF)</summary>

![Демо персистентного A* UI-роутера DroidPath](./assets/demo-droidpath-presentation.gif)

</details>

</div>

**DroidPath** избавляет ИИ-агентов от медленных и дорогих циклов *«скриншот → рассуждение VLM → клик»* при автоматизации Android. Вместо анализа скриншотов на каждом шаге DroidPath стримит живой **Shadow DOM** напрямую из Accessibility/Window API, компилирует переходы между экранами в **персистентный Spatial Graph** и проходит многошаговые маршруты детерминированным **алгоритмом A\*** за миллисекунды — с **нулём промежуточных вызовов LLM**.

Построен на **кроссплатформенном Rust (`droidpath-core`)** без JVM, компактном нативном **MCP CLI (`droidpath-mcp`, ~2.0 МБ)**, **Tauri v2 Desktop HUD (`~3 МБ` установщик)** со встроенным зеркалом экрана H.264 -> WebCodecs (Windows, Linux Wayland/X11, macOS) и **нативных установщиках в 1 клик с SHA-256 проверкой** (`install.sh` / `install.ps1`). Формат `~/.droidpath/shadow_graph.json` на **100% совместим** с нативным macOS-приложением [**AndOnMac**](https://github.com/V0val0x/AndOnMac).

---

## Требования

- Устройство **Android 8.0+ (API 26+)** с включённой **Отладкой по USB** или **Беспроводной отладкой** (root не требуется; необязательный APK Companion включает standalone-режим).
- Установленные **Android Platform Tools (`adb`)** на компьютере:
  - **macOS:** `brew install android-platform-tools`
  - **Windows:** `winget install Google.PlatformTools`
  - **Linux (Debian/Ubuntu):** `sudo apt install adb`

---

## Быстрый старт (Установка в 1 клик)

### Вариант A: Нативные установщики (`install.sh` / `install.ps1` — рекомендуется, Node.js не требуется)

Скачивает готовый нативный бинарник `droidpath-mcp` и `android-daemon.jar` напрямую из [GitHub Releases](https://github.com/V0val0x/DroidPath/releases), фиксирует тег релиза при редиректах на CDN, проверяет **SHA-256** по `checksums.txt` в режиме fail-closed, разворачивает демон по ADB и автоматически настраивает MCP-клиенты (`cursor`, `claude`, `gemini`, `antigravity` или `all`):

**macOS и Linux:**
```bash
# Установка droidpath-mcp + android-daemon.jar и авто-настройка Cursor, Claude Desktop, Gemini CLI и Antigravity:
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all

# Если Android-устройство уже подключено по USB/Wi-Fi, можно сразу развернуть демон:
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

**Windows (PowerShell):**
```powershell
# Установка droidpath-mcp.exe + android-daemon.jar, добавление ~/.droidpath/bin в User PATH и авто-настройка MCP-клиентов:
$env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex

# Если Android-устройство уже подключено по USB/Wi-Fi, можно сразу развернуть демон:
$env:DROIDPATH_DEPLOY="1"; $env:DROIDPATH_CONFIGURE_MCP="all"; irm https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.ps1 | iex

# Или из локального клона с явными параметрами:
.\scripts\install.ps1 -ConfigureMcp all -Deploy
```

После установки `droidpath-mcp` находится в `~/.droidpath/bin/droidpath-mcp` (Windows: `%USERPROFILE%\.droidpath\bin\droidpath-mcp.exe`) рядом с `~/.droidpath/share/android-daemon.jar`:

```bash
droidpath-mcp doctor             # Полная диагностика ADB, устройства, daemon JAR, :27189 и графа
droidpath-mcp deploy             # SHA-256 adb push + adb forward + запуск app_process
droidpath-mcp --stdio            # Запуск stdio JSON-RPC 2.0 MCP-сервера
droidpath-mcp --http --port 8766 # Запуск локального HTTP + SSE MCP-сервера (127.0.0.1:8766/sse)
droidpath-mcp schemas --format openai # Экспорт OpenAI / Anthropic / MCP схем (OpenAI/Anthropic/MCP JSON)
```

> **Установщики Desktop HUD:** Готовые сборки Tauri v2 Desktop HUD (`.dmg`, `.deb`, `.AppImage`, `.msi`, `.exe`) также приложены к каждому [GitHub Release](https://github.com/V0val0x/DroidPath/releases) с контрольными суммами в `checksums.txt`.

---

## Python SDK (`droidpath`), Computer-Use и Cloud Relay

### Python SDK (`packages/droidpath-sdk-python`)
Официальный SDK без внешних зависимостей оборачивает все 9 MCP-инструментов в типизированный клиент `DroidPathClient` и добавляет продуктовые слои:

```bash
pip install droidpath
```

```python
from droidpath import DroidPathClient

with DroidPathClient() as client:
    result = client.navigate_to_node("Night Light", auto_explore=True)
    print(result.status, result.data)
```

- **Переносимые макросы (`client.recording`, `MacroStore`, `client.run_macro`):** запись и воспроизведение параметризованных (`${parameter}`) сценариев через MCP и Cloud Relay с остановкой на `requires_confirmation` и `FLAG_SECURE`.
- **Память агента (`AgentMemory`, `DroidPathAgent`):** SQLite-память эпизодов и фактов с поиском по ключевым словам + цикл планирования (`RulePlanner`, `ScriptedPlanner`, опционально `AnthropicPlanner`).
- **Мост Chrome DevTools (`BrowserSession`):** чтение текста страницы, координат элементов, клики и дерево доступности через CDP с автоочисткой `adb forward`.
- **Лицензии и учёт использования (`UsageGuard`):** тарифы `free` / `pro` / `team`, HMAC-подписанные офлайн-ключи и дневные лимиты.

### Anthropic Computer-Use Adapter (`droidpath-computer-use`)
Drop-in бэкенд для `computer_toolset_20260801` и `computer_20250124`, объединяющий структурированное дерево UI со сжатым JPEG-кадром и проверками безопасности DroidPath:
- Подробнее и воспроизведение 5-задачного бенчмарка: [packages/computer-use-adapter/README.md](packages/computer-use-adapter/README.md).

### Cloud Relay (`droidpath-relay`, `--relay`)
Управление устройствами за NAT по исходящему WebSocket без входящих портов и `adb forward` (sub-ms накладные расходы на loopback):
- Демон подключается флагом `--relay wss://... --device-id ... --relay-token ...`, а клиент/MCP — через `droidpath-mcp --relay` или `DroidPathClient(relay_url=..., relay_token=..., relay_device_id=...)`.
- *Текущее ограничение:* в relay-only режиме `android_type_text` и `BrowserSession` возвращают явную ошибку, так как требуют локальный `adb`. Подробнее: [docs/relay.md](docs/relay.md).

### Headless Docker-Android и стандартизированные JSON-схемы
- Для параллельных headless-контейнеров доступны `--daemon-port 0`, `--wait-boot`, `ADB_SERVER_SOCKET`, `--bind-host` + `DROIDPATH_AUTH_TOKEN` и готовый [`docker-compose.headless.yml`](docker-compose.headless.yml) (подробнее: [docs/headless-docker.md](docs/headless-docker.md)).
- Единый источник JSON-схем для OpenAI, Anthropic и MCP: `droidpath-mcp schemas`, HTTP `GET /schemas/{openai,anthropic,mcp}.json` и папка [`schemas/`](./schemas/) (примеры в [docs/integrations.md](docs/integrations.md)).

---

### Вариант B: Готовые MCP-конфиги для клиентов (Copy-Paste)

После установки из Варианта A (или сборки из исходников) подключите `droidpath-mcp` в любом MCP-клиенте:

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
> На **Windows** укажите `"command": "C:\\Users\\<you>\\.droidpath\\bin\\droidpath-mcp.exe"` и `"C:\\Users\\<you>\\.droidpath\\share\\android-daemon.jar"`. Если `~/.droidpath/bin` добавлен в `PATH`, достаточно `"command": "droidpath-mcp"` и `"args": ["--stdio"]` — сервер сам найдёт `../share/android-daemon.jar`.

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

#### LM Studio / OpenWebUI / MCP Inspector / Локальные ИИ (Loopback HTTP + SSE)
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
> Слушает строго `127.0.0.1` с проверкой RFC 6454 loopback `Origin`/`Host` и контролем `Content-Length`.

---

### Вариант C: Node.js CLI (`packages/droidpath-cli` — из локального клона / `npm link`)

Сопутствующий Node.js CLI (`packages/droidpath-cli`) добавляет идемпотентную установку правил для агентов (`.cursorrules`, `CLAUDE.md`, `GEMINI.md`, `.agent/rules/droidpath.md`, экспорт схем OpenAI tools и компактного промпта для локальных моделей).

> **Примечание:** пакет `droidpath` ещё не опубликован в реестре `npmjs.org`, поэтому сейчас запускайте его из локального клона или через `npm link` (после публикации в npm также заработает `npx -y droidpath ...`):

```bash
git clone https://github.com/V0val0x/DroidPath.git
cd DroidPath

# Запуск напрямую из клона:
node packages/droidpath-cli/bin/droidpath.mjs start --configure
node packages/droidpath-cli/bin/droidpath.mjs doctor

# Или глобальная привязка локально:
npm --prefix packages/droidpath-cli link
droidpath init --client all       # Настройка Cursor, Claude, Gemini CLI, Antigravity, LM Studio и Local AI + правил агента
droidpath rules --format local    # Вывод компактного промпта для локальных LLM (или --format openai для схем инструментов)
droidpath daemon deploy           # SHA-256 adb push + adb forward + app_process
droidpath mcp --stdio             # Запуск нативного Rust MCP-сервера с авто-деплоем демона
```

---

## Android-приложение Companion (standalone-режим)

Необязательный APK Companion запускает DroidPath целиком на телефоне. В **standalone-режиме** Android `AccessibilityService` поднимает тот же NDJSON-протокол daemon на `127.0.0.1:27289`, а локальный **Rust A\* роутер через JNI (`crates/droidpath-android`)** работает прямо на устройстве, поэтому агенту не нужны ни компьютер, ни Shizuku. Если доступен **Shizuku**, приложение может запускать существующий daemon с shell-правами, а **Developer mode** показывает relay URL, токены и QR для подключения `droidpath-mcp --relay`.

- Без root и без компьютера в standalone-режиме (`AccessibilityService` + локальный Rust A\* через JNI).
- Онбординг при первом запуске, сохранённые рецепты (например Night Light), живое дерево экрана, история запусков.
- Опасные и платёжные действия блокируются до явного подтверждения, каждый шаг пишется в локальный audit log.
- Проверено на Pixel 10a (Android 17): рецепт Night Light выполняется из приложения без запущенного Shizuku-daemon.

<div align="center">

![DroidPath Companion](assets/companion.png)

</div>

Исходники: [`android-app/`](android-app) · Архитектура: [ADR-001](docs/adr/ADR-001-droidpath-companion-architecture.md) · План: [docs/companion/roadmap.md](docs/companion/roadmap.md)

## Трёхуровневая кроссплатформенная архитектура

```mermaid
flowchart LR
    Agent["ИИ-агент (Claude / Cursor / Gemini / MCP-клиент)"] <-->|"JSON-RPC 2.0 (stdio / HTTP+SSE)"| CLI["droidpath-mcp (Rust ~2.0 МБ)\nНативный CLI и MCP-сервер"]

    subgraph Host["Windows · Linux · macOS Хост (Rust droidpath-core + Tauri v2 HUD)"]
        CLI <-->|"Поиск путей и пассивное обучение"| Bridge["ShadowGraphBridge"]
        HUD["Tauri v2 Desktop HUD\nscrcpy H.264 -> WebCodecs\nHITL-кнопки и пассивное обучение"] <--> Bridge
        Bridge --> DOM["ShadowDomState + ShadowTreeIndex"]
        Bridge --> Graph["SpatialGraphEngine\nScreenLayoutHasher · Jaccard ≥ 0.90\n~/.droidpath/shadow_graph.json\n(100% совместимость с AndOnMac)"]
        Bridge --> AStar["AStarPathfinder + MacroExecutionEngine\nAuto-Recovery · HITL · FLAG_SECURE"]
        Bridge -->|"Self-Healing Recovery"| Recovery["SHA-256 деплой + перезапуск app_process"]
    end

    subgraph Android["Android-устройство (Без установки APK)"]
        Daemon["android-daemon.jar (Kotlin single-DEX)\napp_process :27189 · NDJSON дифф-поток"]
        Scrcpy["scrcpy-server (H.264 + Control)"]
        Sys["UiAutomation / Accessibility / WindowManager"]
    end

    Daemon <-->|"adb forward tcp:27189"| DOM
    Scrcpy <-->|"Loopback WS -> WebCodecs"| HUD
    AStar -->|"TCP :27189 нативный ввод (ADB fallback)"| Daemon
    Daemon --- Sys
```

1. **Layer 1 — Headless Kotlin Shadow DOM демон (`android-daemon/`):**
   - Автономный **single-DEX JAR (~648 КБ)** (`android-daemon.jar`), запускается через `app_process` без установки APK и выполняет нативный ввод `tap`/`swipe`/`keyevent` через `UiAutomation` напрямую по TCP `:27189` (с zero-fling 120Hz свайпами и авто-fallback на `adb`).
   - Реализует **Privacy by Design** на устройстве: привязывает TCP-сокет строго к локальной петле `127.0.0.1` (`adb forward`) и маскирует `isPassword` / чувствительные поля ввода на `"***"` до отправки по TCP (`:27189`).
   - Стримит полные снимки, инкрементальные NDJSON-диффы, привязку к основному окну приложения (`TYPE_APPLICATION`) под оверлеями `com.android.systemui` и события `SECURE_SCREEN_ACTIVE` / `SECURE_SCREEN_CLEARED` при `FLAG_SECURE` / биометрии по TCP (`:27189`).

2. **Layer 2 — Кроссплатформенное ядро на Rust (`crates/droidpath-core`):**
   - Побитово совместимый FNV-1a 64-bit `ScreenLayoutHasher`: очищает часы, даты, e-commerce токены (`<PRICE>`, `<ETA>`, `<WEIGHT>`), номера банковских карт по алгоритму Луна (`<CARD>`) и контекстные 2FA/OTP-коды (`<OTP>`), декоративные `ImageView` баннеры и системные push-баннеры `com.android.systemui`.
   - `SpatialGraphEngine` строит мультиграф с компактификацией по Жаккару (`>= 0.90`), классификацией опасных рёбер (`HazardousActionClassifier`), деградацией и автоочисткой нестабильных рёбер (`consecutiveFailures`), ациклическим остовным DAG и **100% двусторонней совместимостью `shadow_graph.json`** с Swift `AndOnMac`.
   - **Zero-PII Seed Graph для Android Settings (`SeedGraphCatalog`) и гидратация Seed-to-Real:** поставляется с предзаполненным кросс-девайсным графом на 20 канонических экранов и 19 детерминированных рёбер `com.android.settings` (без координат и PII, с EN/RU и cross-OEM алиасами для Pixel, AOSP, OneUI, HyperOS, OxygenOS). На абсолютно новом телефоне `android_navigate_to_node` строит маршрут с домашнего экрана (`LaunchApp("com.android.settings")`) до *Ночной подсветки*, *Для разработчиков* или *Wi-Fi* с первого запуска и автоматически **гидрирует** пройденные seed-вершины и рёбра в реальные хеши, селекторы и координаты устройства (отключается через `DROIDPATH_DISABLE_SEED_GRAPH=1`).

3. **Layer 3 — A\* роутер, MCP CLI (`crates/droidpath-mcp`) и Tauri v2 Desktop HUD (`apps/droidpath-desktop`):**
   - `AStarPathfinder` + `MacroExecutionEngine` с cold-start исследованием (`android_explore_and_click` / `auto_explore: true`), forward-skip восстановлением (`1 -> 3/4`), размоткой стека экранов `Back-to-Root`, поисковым скроллом `Smart Scroll-to-Selector`, перепланированием после скролла, универсальным закрытием промо-попапов (`UniversalDismissDetector`), смахиванием пуш-уведомлений, HITL-подтверждением опасных действий (`requires_confirmation` / `confirmed: true`) и паузой на `FLAG_SECURE` (таймаут ожидания 60 с по умолчанию).
   - **LLM Onboarding и правила:** включает готовые `.cursorrules`, `CLAUDE.md`, `GEMINI.md` и `docs/system_prompt.md` (идемпотентно устанавливаются через `packages/droidpath-cli` `init` / `rules`), чтобы облачные и локальные модели работали через Shadow DOM и не спамили `android_screenshot`.
   - **Tauri v2 Desktop HUD** объединяет встроенное зеркало экрана (`scrcpy-server` H.264 -> WebCodecs `<canvas>` с автоматическим fallback на `screencap`), трёхцветный **Agentic HUD** (**Красный** — автономная работа, **Жёлтый** — ожидание подтверждения HITL с интерактивными кнопками *Approve / Cancel*, **Синий** — ожидание биометрии / `FLAG_SECURE`) и интерактивный SVG-инспектор графа (с визуальным разделением seed и гидрированных вершин) в одном окне — работает на **Windows, macOS и Linux Wayland/X11** и сохраняет пассивное обучение кликами.

---

## Замеры на устройстве и бенчмарк Computer-Use

**Живые замеры на Pixel 10a (`com.android.settings`, 54 узла, `node scripts/benchmark_agentic.mjs --mode live --json`):**
- **Чтение Shadow DOM:** **`0.32 мс`** в установившемся режиме (`41.89 мс` холодное подключение) против **`2 423.9 мс`** `adb uiautomator dump` (**в 7 575 раз быстрее** · `10.7 КБ` против `29.4 КБ` XML)
- **Сквозная навигация (`Display`, `Battery`, `About phone`):** **`100%` (3/3)** за **`603 мс` Cold-Start** и **`561 мс` Warm A\***
- **Opt-In Hybrid Vision (`include_vision: true`, JPEG q45):** **`452.33 мс` · `38.6 КБ`** против **`658.1 мс` · `235.3 КБ` PNG** (`adb screencap -p`)

**Воспроизводимый бенчмарк Anthropic Computer-Use (`compare_computer_use.py`, 5 задач Settings, mock Android daemon, scripted oracle):**
- **Токены:** **`28 254 → 11 037`** (**в `2.56×` меньше токенов**, `12` VLM-шагов против `5` вызовов DroidPath)
- **Стоимость:** **`$0.10204 → $0.03911`** (**в `2.61×` дешевле**)
- **Модельная задержка и успех:** **`24.03 с → 10.02 с`** при паритете **`5/5 vs 5/5` (`100%`)**

Маршрут: *«Navigate to Show layout bounds»* (`Home > Settings > System > Developer Options > Show Layout Bounds`):

| Метрика | Классический VLM-цикл со скриншотами | **DroidPath A\* + нативный демон (`:27189`)** |
| :--- | :---: | :---: |
| **Промежуточные вызовы LLM** | 7–9 обращений к vision-модели (~15k tok) | **0 вызовов (0 vision-токенов)** |
| **Полное время маршрута** | ~30 000–40 000 мс (оценка) | **2 003 мс** (7 шагов · 1x live) |
| **Обратная связь и ввод** | Тяжёлые PNG (`screencap`) + stateless ADB | Субмиллисекундный Shadow DOM NDJSON + нативный `UiAutomation` `:27189` |

## Сравнение с аналогами

Существующие решения используют stateless ADB-биндинги, что даёт 2–4 секунды задержки на каждое действие и заставляет LLM микроменеджить интерфейс. DroidPath (и [AndOnMac](https://github.com/V0val0x/AndOnMac)) использует персистентный направленный ациклический граф (DAG) и A*-маршрутизацию на Windows, Linux и macOS, снижая latency до `<1s` на клик и полностью снимая нагрузку с LLM при навигации по известным маршрутам.

| Инструмент | Подход к автоматизации | Задержка на шаг | Нагрузка на LLM | Зеркалирование и HUD |
| :--- | :--- | :---: | :--- | :--- |
| **Mobile MCP / Maestro MCP / adbridge** | Stateless-обёртки над ADB / `uiautomator` | 2–4 с | LLM планирует каждый клик и свайп | Нет |
| **Appium / CursorTouch** | WebDriver-сессии или циклы по скриншотам | 2–5 с | Частые запросы к модели и опрос DOM | Внешнее / VNC |
| **DroidPath (Rust + Tauri v2 / AndOnMac)** | Персистентный DAG + A*-роутер + Shadow DOM демон | `<1s` / шаг | `0` промежуточных вызовов на известных маршрутах | Tauri v2 WebCodecs / 120Hz Metal + 3-цветный HUD |

---

## Сборка из исходников

Требования: Rust (`stable`), `adb`, Node.js 18+ (для CLI и фронтенда Tauri), JDK 17 (только для пересборки `android-daemon.jar`).

```bash
git clone https://github.com/V0val0x/DroidPath.git
cd DroidPath

# 1. Тесты Rust ядра, MCP-сервера и Cloud Relay
cargo test -p droidpath-core -p droidpath-mcp -p droidpath-relay

# 2. Сборка нативного release-бинарника droidpath-mcp (~2.0 МБ, без JVM)
cargo build --release -p droidpath-mcp

# 3. Тесты Python SDK и Computer-Use адаптера
pytest packages/droidpath-sdk-python/tests -q
pytest packages/computer-use-adapter/tests -q
python packages/computer-use-adapter/benchmarks/compare_computer_use.py

# 4. Тесты Node.js CLI и установщиков
npm --prefix packages/droidpath-cli test

# 5. Запуск / сборка кроссплатформенного Tauri v2 Desktop HUD
cd apps/droidpath-desktop
npm install
npm run tauri dev      # или: npm run tauri build

# 6. (Опционально) Пересборка Kotlin single-DEX android-daemon.jar
./android-daemon/scripts/build-dex.sh
npm --prefix packages/droidpath-cli run sync-daemon
```

---

## Доступные MCP-инструменты (9 инструментов)

| Инструмент | Описание |
| :--- | :--- |
| `android_navigate_to_node` | A\* маршрутизация по сохранённым и seed-экранам к целевому тексту, `resource-id`, пакету или каноническому хешу (`0x...`), включая cold-start `auto_explore: true` и HITL `confirmed: true` |
| `android_explore_and_click` | Dynamic Auto-Explore без предварительной записи графа: скоринг живого Shadow DOM, поисковый скролл со сменой направления у дна, клик и достраивание рёбер DAG на лету (либо топ-20 PII-очищенных `candidates`) |
| `android_get_ui_tree` | Чтение дерева UI из быстрого Shadow DOM потока за `<1ms` (с fallback на `uiautomator`) |
| `android_graph_stats` | Статистика графа: число вершин/рёбер (`seed_vertex_count`, `hydrated_vertex_count`), текущий хеш, состояние демона, путь сохранения |
| `android_list_devices` | Список подключённых Android-устройств по USB и Wi-Fi ADB |
| `android_tap_element` | Клик по `(x, y)` или семантике (`text` / `resource_id` / `content_desc`) с записью в граф |
| `android_swipe` | Свайп `(x1, y1) -> (x2, y2)` с обучением ребра графа |
| `android_type_text` | Ввод ASCII и Unicode/кириллического текста (через безопасную вставку буфера обмена) в активное поле |
| `android_keyevent` | Отправка системных кнопок (`HOME`, `BACK`, `ENTER`, `RECENTS`/`APP_SWITCH`, `VOLUME_UP`, `VOLUME_DOWN`, `POWER`) |

---

## Безопасность, приватность и SHA-256 целостность релизов

Подробная политика безопасности и порядок сообщений об уязвимостях: [SECURITY.md](./SECURITY.md).

- **Zero-PII на устройстве и на диске:** поля паролей маскируются в `***` внутри `android-daemon` до стриминга; номера карт (проверка Луна) и 2FA/OTP-коды очищаются в `<CARD>` / `<OTP>` до хеширования и записи в `shadow_graph.json`.
- **Строго Loopback (`127.0.0.1`):** и `android-daemon` (`127.0.0.1:27189`), и `droidpath-mcp --http` (`127.0.0.1:8766`) слушают только `127.0.0.1`, проверяют RFC 6454 loopback `Origin`/`Host` и `Content-Length` (защита от DNS rebinding и CSRF) и поддерживают `Authorization: Bearer <token>`.
- **Обязательные шлюзы HITL и биометрии:** необратимые действия (`Pay`, `Buy`, `Transfer`, `Send`, `Delete`, `Factory Reset`) останавливаются со статусом `requires_confirmation` до явного `confirmed: true`; экраны `FLAG_SECURE` / биометрии немедленно ставят автоматизацию на паузу (`secure_screen_active`).
- **Проверка SHA-256 релизов:** каждый GitHub Release публикует `checksums.txt`; `install.sh`, `install.ps1` и `packages/droidpath-cli` проверяют SHA-256 в режиме fail-closed с 2-hop фиксацией CDN redirect URL и атомарной установкой.

---

## Нативный компаньон для macOS

- [**AndOnMac**](https://github.com/V0val0x/AndOnMac) — нативное macOS-приложение зеркалирования 120Hz (VideoToolbox + Metal) на Swift с полной 100% совместимостью формата `shadow_graph.json`.

## Лицензия

MIT License © 2026 Kirill Zaitsev. См. [LICENSE](./LICENSE).
