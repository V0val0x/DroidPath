Когда делаешь AI-агента под Android, почти сразу упираешься в цикл `screencap → VLM → tap`: на **Pixel 10a** один `adb screencap -p` занимает **704.4 мс** (230 КБ PNG), а `adb uiautomator dump` — **2.5 секунды** и ~29 КБ сырого XML (~7 340 токенов) на каждом шаге.

Сделал **DroidPath** (Kotlin + Rust, MIT), чтобы убрать этот цикл:

- **Стрим дерева без root и APK:** на телефон через `adb` и `app_process` запускается headless Kotlin-демон и шлёт инкрементальные диффы `Accessibility`-дерева по локальному TCP. Полный RPC-запрос с хоста за деревом: **37.68 мс** в установившемся режиме (**65.40 мс** на первом вызове) вместо **2 504.7 мс** у `uiautomator dump`. Методики и лог: [docs/benchmarks.md](benchmarks.md), `benchmarks/logs/agentic_live_2026-12-08.json`.
- **Устойчивый граф маршрутов на A\*:** `ScreenLayoutHasher` вычищает шум (`<CLOCK>`, `<DATE>`, цены, бейджи, `com.android.systemui`-шторку и промо-баннеры) до 64-bit FNV-1a, строит граф экранов и дальше ходит по знакомым путям локально — **1 вызов LLM вместо 4+**.
- **Self-healing и Hybrid Vision:** при промахе селектора агент получает структурированную дельту экрана (`ActionFailureFeedback`) вместо голой ошибки. Картинка включается строго по запросу (`include_vision: true` → сжатый JPEG `540×1212`, **38 742 байта** вместе с деревом за **826.45 мс**, лог `benchmarks/logs/agentic_live_2026-12-08.json`) и жёстко блокируется на `FLAG_SECURE` и биометрии.
- **MCP + OpenAI/Anthropic + Docker:** stdio/HTTP+SSE сервер, экспорт готовых JSON-схем (`schemas/`) для LangChain/CrewAI и `--daemon-port 0` + `ADB_SERVER_SOCKET` для headless Docker-эмуляторов.

**Цифры на живом Pixel 10a (`com.android.settings`, 59 узлов, лог `benchmarks/logs/agentic_live_2026-12-08.json`):**
- Дерево, полный RPC-запрос с хоста: **37.68 мс** в установившемся режиме против **2 504.7 мс** (`uiautomator dump`).
- Живые переходы `Display` / `Battery` / `About phone`: **100% (3/3)**, в среднем **601 мс** Cold (Seed Graph) и **563 мс** на тёплом A\*.
- По модели API, не по живым запускам LLM (`$3 / 1M` токенов; [docs/benchmarks.md](benchmarks.md), раздел 4) 1 000 типовых задач: **~$0.12** на тёплых маршрутах против **~$23** на чистом Vision и **~$88** на XML-дампах.

Установка одной строкой (macOS/Linux):
```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

Код и бенчмарки (`MIT`): https://github.com/V0val0x/DroidPath

Кто уже крутит мобильных агентов — на чём у вас держится связка с устройством и как режете расходы на контекст?
