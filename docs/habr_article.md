Когда делаешь AI-агента под Android, почти сразу упираешься в цикл `screencap → VLM → tap`: на **Pixel 10a** один `adb screencap -p` занимает **658 мс** (235 КБ PNG), а `adb uiautomator dump` — **2.42 секунды** и ~29 КБ сырого XML (~7 340 токенов) на каждом шаге.

Сделал **DroidPath** (Kotlin + Rust, MIT), чтобы убрать этот цикл:

- **Стрим дерева без root и APK:** на телефон через `adb` и `app_process` запускается headless Kotlin-демон и шлёт инкрементальные диффы `Accessibility`-дерева по локальному TCP. Чтение дерева в памяти: **0.32 мс** (холодный коннект **41.89 мс**) вместо **2 423.9 мс**.
- **Устойчивый граф маршрутов на A\*:** `ScreenLayoutHasher` вычищает шум (`<CLOCK>`, `<DATE>`, цены, бейджи, `com.android.systemui`-шторку и промо-баннеры) до 64-bit FNV-1a, строит граф экранов и дальше ходит по знакомым путям локально — **1 вызов LLM вместо 4+**.
- **Self-healing и Hybrid Vision:** при промахе селектора агент получает структурированную дельту экрана (`ActionFailureFeedback`) вместо голой ошибки. Картинка включается строго по запросу (`include_vision: true` → сжатый JPEG `540×1212`, **38.6 КБ** вместе с деревом за **452 мс**) и жёстко блокируется на `FLAG_SECURE` и биометрии.
- **MCP + OpenAI/Anthropic + Docker:** stdio/HTTP+SSE сервер, экспорт готовых JSON-схем (`schemas/`) для LangChain/CrewAI и `--daemon-port 0` + `ADB_SERVER_SOCKET` для headless Docker-эмуляторов.

**Цифры на живом Pixel 10a (`com.android.settings`, 54 узла):**
- Холодное дерево: **0.32 мс** steady-state против **2 423.9 мс** (`uiautomator dump`).
- Живые переходы `Display` / `Battery` / `About phone`: **100% (3/3)**, в среднем **603 мс** Cold (Seed Graph) и **561 мс** на тёплом A\*.
- По модели API (`$3 / 1M` токенов) 1 000 типовых задач: **~$0.12** на тёплых маршрутах против **~$23** на чистом Vision и **~$88** на XML-дампах.

Установка одной строкой (macOS/Linux):
```bash
curl -fsSL https://raw.githubusercontent.com/V0val0x/DroidPath/main/scripts/install.sh | bash -s -- --configure-mcp all --deploy
```

Код и бенчмарки (`MIT`): https://github.com/V0val0x/DroidPath

Кто уже крутит мобильных агентов — на чём у вас держится связка с устройством и как режете расходы на контекст?
