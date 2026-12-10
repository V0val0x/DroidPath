# DroidPath: дорожная карта роста (2.5.2 → 3.0) — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** превратить DroidPath из «ещё одного Android MCP» в единственный инструмент, который (1) доказанно дешевле и надёжнее скриншотных агентов на публичном бенчмарке, (2) запоминает и раздаёт маршруты по приложениям (Route Packs) и (3) превращает сценарии агента в детерминированные тесты для CI.

**Architecture:** все новые возможности строятся на уже существующих частях: MCP-диспетчер `DroidPathMcpServerCore::execute_tool_inner` (`crates/droidpath-core/src/mcp/protocol.rs`), граф `SpatialGraphEngine` с `export_graph_json` / `merge_seed_graph` (`crates/droidpath-core/src/spatial_graph/engine.rs`), классификатор `HazardousActionClassifier` и редактор `ScreenLayoutHasher::redact_pii`, Python SDK `DroidPathClient` (`packages/droidpath-sdk-python/src/droidpath/client.py`). Новый код — отдельные небольшие модули рядом с ними, без переписывания больших файлов.

**Tech Stack:** Rust 2021 (tokio, serde_json, chrono, uuid — уже в зависимостях), Python ≥3.9 только stdlib в SDK, Node CLI (`packages/droidpath-cli`), Kotlin daemon, GitHub Actions, `reactivecircus/android-emulator-runner@v2`, `charmbracelet/vhs` для терминального демо, AndroidWorld (google-research/android_world) для бенчмарка.

**Spec:** этого документа (разделы «Стратегия» и «Сверка с внешним аудитом README» ниже) + `benchmarks/androidworld/RESULTS_2026-12-08.md` (правила публикации P2-9) + `docs/good-first-issues.md` (из stash, пункты 2–4) + `docs/companion/fdroid-submission.md` (блокеры F-Droid).

## Стратегия: почему это взлетит

Звёзды на GitHub у инфраструктуры для агентов приходят из трёх источников, и план закрывает каждый:

| Источник звёзд | Что нужно увидеть человеку | Фаза |
|---|---|---|
| «Вау» за 10 секунд | GIF в README: агент сам проходит сценарий, рядом счётчик токенов и цены | 1 |
| Доказательство | Число на AndroidWorld с ценой за задачу против скриншотного агента, честно оформленное | 2 |
| Уникальность | Route Packs: агент открывает незнакомое приложение и сразу идёт по готовому маршруту из общего каталога. Ни у mobile-mcp, ни у Appium, ни у скриншотных агентов этого нет | 3 |
| Повседневная польза | `droidpath test` + GitHub Action: сценарии агента становятся бесплатными детерминированными тестами | 4 |
| Охват | Установка в один клик (Claude Desktop extension, Homebrew), запуск на HN/PH/Reddit, good first issues | 5 |

Порядок жёсткий: запуск (фаза 5) только после демо (фаза 1) и чисел с файлом результатов. Первая волна может идти с числами free_bench; платный прогон AndroidWorld её не блокирует (см. «Приоритет по эффекту на продвижение»). Без демо и чисел пост на HN тратит единственную попытку.

Уточнение по фазе 2 (план починки бенчмарков, 2026-12-10). Бенчмарк даёт доверие, а не звёзды: звёзды приходят из демо, понятного первого экрана README и дистрибуции (npm, реестр MCP, посты). Лидерборд AndroidWorld самозаявленный и близок к насыщению, поэтому главный аргумент фазы 2 строится на том, чего нет у других: шлюз опасных действий (сколько реальных опасных действий остановлено при нуле лишних остановок), работа без скриншотов, действия и токены на решённую задачу, воспроизводимость за 0 $ через free_bench. Процент решённых задач публикуется рядом, но не как заголовок. Платный прогон (Task 11) идёт после демо и публикации пакетов, а не раньше.

## Сверка с внешним аудитом README (2026-12-09)

Владелец принёс внешний разбор витрины проекта. Тезисы проверены по репозиторию; что не проверяется отсюда, помечено, и в план не берётся как факт.

| Тезис аудита | Что показала проверка | Решение |
|---|---|---|
| Демо спрятано: GIF под `<details>`, видео ведёт на скачивание `.mp4` из Releases | Подтверждено: `README.md:22-29` | Task 20 (слот автоплей-видео наверху) и Task 6 (реальные демо) |
| Расхождение в цифрах: `37.68 ms` в README и `0.32 ms` в статье и старом changelog | `37.68 ms` есть в README, `docs/benchmarks.md`, `docs/press-kit.md`; `0.32 ms` есть в `docs/compatibility.md`; заголовок DEV.to и «7 575×» в репозитории не найдены | Task 20: две именованные методики и автоматическая проверка чисел `scripts/check_claims.py` |
| В Cloud Relay висит устаревшее ограничение про `android_type_text` | `README.md:203` содержит его; исправление числится в CHANGELOG 2.5.1; часть про `BrowserSession` здесь не перепроверялась | Task 20, сверить с `docs/relay.md` перед правкой |
| Три инструмента помечены `(next release)` | Подтверждено: `README.md:274-276`, `docs/index.html:236-238`. Пометка пока правдива: инструменты есть в `main`, но не в опубликованном 2.5.1 | Пометки исчезают вместе с релизом в Task 6, раньше не трогать. Версия остаётся 2.5.2, а не 2.6.0 |
| Слишком много продуктов в первом экране | Принимается как гипотеза (подсчёт не делался) | Task 20: один слоган и три строки пользы, список компонентов ниже |
| «Синдром Night Light»: все примеры в Settings | Принимается как гипотеза; дешёвое лечение | Task 6: демо на реальных приложениях; Night Light остаётся только самотестом CI |
| `curl \| bash` отпугивает, нужны `npx`, `uvx`, `brew` | `npx droidpath` есть в плане; PyPI-пакета-запускалки `droidpath-mcp` нет | Task 20 (порядок команд), Task 17; `uvx` в README не писать, пока пакета нет |
| Нужна честная матрица против mobile-mcp, Droidrun, Maestro, Appium | `docs/comparison.md` существует | Task 20: каждая ячейка со ссылкой на источник |
| AndroidWorld дал Droidrun волну звёзд; цели «5× быстрее, 10× дешевле» | Не проверялось; цели не принимаются | Фаза 2 без изменений: порог из Task 11 (≥ 70% и ≥ 3×), публикуется то, что в логах |
| Структурное хэширование экранов для динамических приложений | Идея принимается: сегодня хэш чувствителен к тексту списков | Task 22, до Route Packs |
| Автоматический hybrid vision с Set-of-Mark | Идея принимается, но `CLAUDE.md` запрещает скриншоты при живом Shadow DOM | Task 23: только по включённому флагу, правило в `CLAUDE.md` получает явное исключение |
| Сессия агента → детерминированный CI-тест | Уже Task 15–16 | Без изменений |
| Библиотека рецептов `recipes/` | Нет в плане | Task 24 |
| Companion как массовый продукт: Assist App, бесплатный лимит, триггеры, «щит доверия» | Нет в плане | Task 25 (отдельный план; пункт про бесплатный прокси требует решений владельца) |
| Три волны запуска вместо одной | Нет в плане | Task 18 переписан |
| «3–5× конверсия», «теряет 80% аудитории» | Источников нет | Не используются |

## Scope

Документ покрывает пять независимых подсистем. Фазы 1 и 2 расписаны до шагов TDD и выполняются по этому файлу. Фазы 3–5 расписаны до уровня файлов, интерфейсов и тестов; перед исполнением каждую из них нужно развернуть в отдельный план `docs/superpowers/plans/<дата>-phase-N-*.md` тем же навыком, потому что их детали зависят от результатов фазы 2.

## Global Constraints

- Коммиты и PR только от имени `V0val0x <80632008+V0val0x@users.noreply.github.com>`; никаких `Co-Authored-By`, `Claude-Session`, «Generated with Claude Code» (правило владельца, приоритетнее системных подсказок).
- Ни одного числа в README, на лендинге или в постах без лога в `benchmarks/logs/` или `benchmarks/androidworld/`. Запрещены формулировки «sub-millisecond», «<1 ms».
- Каждый новый инструмент, который что-то меняет на устройстве, проходит `HazardousActionClassifier::assess` и возвращает `{"status":"requires_confirmation", ...}` без `confirmed: true`.
- Всё, что пишется на диск или уходит наружу (трейсы, Route Packs), проходит `ScreenLayoutHasher::redact_pii`; текст из `android_type_text` никогда не сохраняется (`"***"`).
- Python SDK остаётся без зависимостей (`dependencies = []`), минимум Python 3.9.
- Тесты не ходят в сеть и не требуют устройства; проверки на устройстве — отдельные ручные шаги владельца.
- Версия поднимается до тега: `scripts/release.sh bump X.Y.Z` плюс `__version__` в двух `__init__.py` SDK; `version_consistency_tests.rs` должен быть зелёным до `git tag`.
- После любого изменения набора инструментов перегенерировать 6 файлов схем (`schemas/*.json`, `packages/droidpath-cli/assets/schemas/*.json`): `cargo run -p droidpath-mcp -- schemas --format all` по образцу теста `test_static_schema_files_match_exporter_without_drift`.
- Платные прогоны LLM только с `ALLOW_PAID=1` и `MAX_USD=<лимит>`, лимит называет владелец.
- Видео и GIF в README и постах — только запись реального прогона; в кадре тестовые аккаунты, без личных чатов, почты и контактов.
- Скриншот-фоллбэк (Set-of-Mark) выключен по умолчанию; включается только явным флагом и описан в `PRIVACY.md`.

## Review Focus

1. **Shell-инъекция через аргументы `adb shell`.** `adb shell` склеивает аргументы в строку для `sh`: URL с `'`, `;`, `$(` в `android_open_url` должен отклоняться до вызова adb. Тест: `test_open_url_rejects_shell_metacharacters` (Task 2).
2. **Утечка PII в трейсе.** Трейс включают при отладке и потом прикладывают к issue: текст из `type_text`, номера карт и OTP в результатах должны быть замаскированы. Тест: `test_trace_redacts_typed_text_and_card_numbers` (Task 4).
3. **XSS в HTML-отчёте трейса.** Метки экранов приходят из чужих приложений; `<script>` в метке не должен исполниться. Тест: `test_trace_report_escapes_html` (Task 5).
4. **Route Pack из интернета.** Импорт чужого пакета не должен добавить опасные рёбра (оплата, удаление) и не должен падать на мусорном JSON. Тесты: `route_pack_drops_hazardous_edges`, `route_pack_rejects_unknown_schema` (Фаза 3, Task 12).
5. **Долгое нажатие вне экрана и абсурдная длительность.** `duration_ms` вне 300–5000 и координаты < 0 возвращают ошибку без вызова adb. Тест: `test_long_press_validates_inputs_before_adb` (Task 1).

---

## Карта файлов

| Файл | Действие | Ответственность |
|---|---|---|
| `crates/droidpath-core/src/adb/mod.rs` | Modify | `dispatch_long_press`, `start_view_intent`, `screen_info` |
| `crates/droidpath-core/src/mcp/protocol.rs` | Modify | 3 определения инструментов + 3 ветки `match` + вызов трейса в `execute_tool` |
| `crates/droidpath-core/src/mcp/url_guard.rs` | Create | валидация URL для `android_open_url` |
| `crates/droidpath-core/src/mcp/screen_info.rs` | Create | парсеры `wm size`, `wm density`, ориентации |
| `crates/droidpath-core/src/mcp/trace.rs` | Create | JSONL-трейс вызовов инструментов |
| `crates/droidpath-core/src/mcp/trace_report.rs` | Create | самодостаточный HTML-отчёт по трейсу |
| `crates/droidpath-core/src/mcp/mod.rs` | Modify | `pub mod` для новых модулей |
| `crates/droidpath-mcp/src/main.rs` | Modify | флаг `--trace <dir>`, подкоманда `trace view` |
| `crates/droidpath-core/tests/agentic_v23_tests.rs` | Modify | тесты новых инструментов |
| `crates/droidpath-core/tests/trace_tests.rs` | Create | тесты трейса и отчёта |
| `crates/droidpath-core/tests/bridge_mcp_tests.rs:340` | Modify | число инструментов |
| `packages/droidpath-sdk-python/src/droidpath/client.py` | Modify | `long_press`, `open_url`, `screen_info` |
| `packages/droidpath-sdk-python/tests/{test_unit.py,test_integration.py,fake_mcp_server.py}` | Modify | число инструментов и фейковые ответы |
| `docs/demo/nightlight.tape` | Create | сценарий VHS для GIF |
| `benchmarks/androidworld/*` | Create (из stash) | харнесс AndroidWorld |
| `crates/droidpath-core/src/spatial_graph/route_pack.rs` | Create (фаза 3) | формат и фильтры Route Pack |
| `packages/droidpath-sdk-python/src/droidpath/testing.py` | Create (фаза 4) | раннер детерминированных сценариев |
| `action.yml` | Create (фаза 4) | GitHub Action |

---

# Фаза 1. Релиз 2.5.2: недостающие инструменты, трейс, демо

Цель фазы: закрыть самые частые «а умеет ли он…» (долгое нажатие, открыть ссылку, размер экрана), дать отладку, которой нет у конкурентов, и снять GIF для README. Итог — релиз 2.5.2 с 15 инструментами.

### Task 1: `android_long_press`

**Files:**
- Modify: `crates/droidpath-core/src/adb/mod.rs` (рядом с `dispatch_swipe`, ~строка 481)
- Modify: `crates/droidpath-core/src/mcp/protocol.rs` (`tool_definitions` ~263; `execute_tool_inner` рядом с `"android_tap_element"`)
- Modify: `crates/droidpath-core/tests/agentic_v23_tests.rs`, `crates/droidpath-core/tests/bridge_mcp_tests.rs:340`
- Modify: `packages/droidpath-sdk-python/src/droidpath/client.py`, `packages/droidpath-sdk-python/tests/{fake_mcp_server.py,test_unit.py,test_integration.py}`
- Modify: 6 файлов схем

**Interfaces:**
- Consumes: `DroidPathAdbRunner::execute(&self, args: &[&str], timeout_secs: f64)`, поиск узла так же, как в `"android_tap_element"` (по `label`), `HazardousActionClassifier::assess`.
- Produces: `pub async fn dispatch_long_press(&self, serial: &str, x: i32, y: i32, duration_ms: u32) -> Result<(), DroidPathAdbError>`; MCP-инструмент `android_long_press` с параметрами `label?: string`, `x?: integer`, `y?: integer`, `duration_ms?: integer (default 600, 300..=5000)`, `device_serial?: string`, `confirmed?: boolean`; SDK `DroidPathClient.long_press(self, label: Optional[str] = None, *, x: Optional[int] = None, y: Optional[int] = None, duration_ms: int = 600, device_serial: Optional[str] = None, confirmed: bool = False, timeout: Optional[float] = None) -> ToolResult`.

- [ ] **Step 1: Write the failing test** в `agentic_v23_tests.rs`, по образцу `test_launch_app_validates_package_before_touching_adb`:

```rust
#[tokio::test]
async fn test_long_press_validates_inputs_before_adb() {
    let tmp = std::env::temp_dir().join(format!("droidpath_lp_{}.json", uuid::Uuid::new_v4()));
    let manager = DroidPathManager::new(0, tmp, None, DroidPathAdbRunner::default(), None, None);
    let core = DroidPathMcpServerCore::new(manager);
    let mut args = Map::new();

    let missing = core.execute_tool("android_long_press", &args).await;
    assert!(missing.is_error);
    assert!(missing.text.contains("Provide 'label' or both 'x' and 'y'"));

    args.insert("x".into(), json!(-5));
    args.insert("y".into(), json!(100));
    let neg = core.execute_tool("android_long_press", &args).await;
    assert!(neg.is_error && neg.text.contains("Coordinates must be >= 0"));

    args.insert("x".into(), json!(100));
    args.insert("duration_ms".into(), json!(10_000));
    let long = core.execute_tool("android_long_press", &args).await;
    assert!(long.is_error && long.text.contains("duration_ms must be between 300 and 5000"));
}
```

Обновить `bridge_mcp_tests.rs:340` на `assert_eq!(tools.len(), 13);`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `cargo test -p droidpath-core --test agentic_v23_tests test_long_press_validates_inputs_before_adb --test bridge_mcp_tests`
Expected: FAIL — `Unknown tool` в тексте и `left: 12, right: 13`.

- [ ] **Step 3: Implement** `dispatch_long_press` как `input swipe x y x y duration_ms` (тот же жест, что системное долгое нажатие), таймаут `duration_ms/1000 + 4.0`. В `tool_definitions` добавить определение (описание: «Long-presses a node found by label, or raw x/y, for duration_ms (default 600). Use for context menus and drag handles.»). В `execute_tool_inner`: валидация в порядке теста до любого adb; при `label` — найти узел тем же путём, что `android_tap_element`, и взять `center_x/center_y`; для найденного узла вызвать `HazardousActionClassifier::assess_node(&node)` и вернуть `requires_confirmation`, если `is_hazardous && !confirmed`. Ответ: `{"status":"pressed","x":..,"y":..,"duration_ms":..}` плюс `feedback` как у tap.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cargo test -p droidpath-core`
Expected: PASS, включая `test_static_schema_files_match_exporter_without_drift` только после регенерации схем: `cargo run -p droidpath-mcp -- schemas --format all` (скопировать вывод в 6 файлов, как требует тест).

- [ ] **Step 5: SDK.** В `fake_mcp_server.py` добавить `"android_long_press"` в список; в `test_unit.py:49,203` и `test_integration.py:20` — `13`. Добавить тест `test_long_press_sends_arguments` (проверяет по `FAKE_RPC_LOG`, что ушло `{"label":"Wi-Fi","duration_ms":600}`), затем метод `long_press` с `_require_int("duration_ms", duration_ms, 300, 5000)`.

Run: `cd packages/droidpath-sdk-python && python -m pytest tests -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add crates packages schemas
git commit -m "feat(tools): add android_long_press"
```

### Task 2: `android_open_url`

**Files:**
- Create: `crates/droidpath-core/src/mcp/url_guard.rs`
- Modify: `crates/droidpath-core/src/mcp/mod.rs`, `protocol.rs`, `adb/mod.rs`, тесты и SDK как в Task 1

**Interfaces:**
- Produces: `pub fn validate_open_url(raw: &str) -> Result<String, String>` (возвращает обрезанный URL); `pub async fn start_view_intent(&self, serial: &str, url: &str) -> Result<String, DroidPathAdbError>`; инструмент `android_open_url(url: string, device_serial?, confirmed?)`; SDK `open_url(self, url: str, *, device_serial=None, confirmed=False, timeout=None) -> ToolResult`.

- [ ] **Step 1: Write the failing tests** (unit-тесты в `url_guard.rs`):

```rust
#[test]
fn accepts_web_and_app_links() {
    assert_eq!(validate_open_url(" https://example.com/a?b=1 ").unwrap(), "https://example.com/a?b=1");
    assert!(validate_open_url("market://details?id=org.fdroid.fdroid").is_ok());
    assert!(validate_open_url("geo:48.30,14.29").is_ok());
}
#[test]
fn rejects_local_and_script_schemes() {
    for bad in ["file:///sdcard/x", "content://sms/inbox", "javascript:alert(1)", "intent:#Intent;end", ""] {
        assert!(validate_open_url(bad).is_err(), "{bad}");
    }
}
#[test]
fn test_open_url_rejects_shell_metacharacters() {
    for bad in ["https://a.b/'x", "https://a.b/;reboot", "https://a.b/$(id)", "https://a.b/`id`", "https://a.b/\nx", "https://a.b/ x"] {
        assert!(validate_open_url(bad).is_err(), "{bad:?}");
    }
}
```

И интеграционный тест в `agentic_v23_tests.rs`: `android_open_url` с `https://pay.example.com/checkout` возвращает `requires_confirmation` (решение: оценивать `HazardousActionClassifier::assess(None, &format!("open {url}"), Some(url), None)`), счётчик инструментов → 14.

- [ ] **Step 2: Run** `cargo test -p droidpath-core url_guard` — Expected: FAIL (модуля нет).

- [ ] **Step 3: Implement** `validate_open_url`: длина ≤ 2048; разрешённые схемы `http`, `https`, `market`, `geo`, `tel`, `mailto` и кастомные `^[a-z][a-z0-9+.-]{1,30}://` кроме `file`, `content`, `javascript`, `intent`, `data`; запрещённые символы: пробелы и управляющие, `'`, `"`, `` ` ``, `$`, `;`, `|`, `&` вне query (решение: `&` разрешён только после `?`), `<`, `>`, `\`. `start_view_intent` вызывает `adb -s S shell am start -a android.intent.action.VIEW -d '<url>'` — URL в одинарных кавычках безопасен, потому что `'` запрещён валидатором. Ответ инструмента: `{"status":"started","url":...,"am_output":...}`; если вывод `am` содержит `Error:` — `is_error: true`.

- [ ] **Step 4: Run** `cargo test -p droidpath-core` после регенерации схем — Expected: PASS.

- [ ] **Step 5: SDK** — тест `test_open_url_sends_url`, метод `open_url` с `_require_text("url", url)`, счётчики → 14. Run: `python -m pytest tests -q` — PASS.

- [ ] **Step 6: Commit** `git commit -m "feat(tools): add android_open_url with a strict URL guard"`

### Task 3: `android_get_screen_info`

**Files:**
- Create: `crates/droidpath-core/src/mcp/screen_info.rs`
- Modify: `protocol.rs`, `mod.rs`, тесты, SDK

**Interfaces:**
- Produces: `pub struct ScreenInfo { pub width: i32, pub height: i32, pub density_dpi: i32, pub rotation: u8, pub orientation: &'static str }` (`Serialize`); `pub fn parse_wm_size(out: &str) -> Option<(i32, i32)>` (берёт `Override size`, если есть, иначе `Physical size`); `pub fn parse_wm_density(out: &str) -> Option<i32>` (так же с `Override density`); `pub fn parse_rotation(dumpsys_input: &str) -> Option<u8>` (`SurfaceOrientation: N`); инструмент `android_get_screen_info(device_serial?)` без опасных действий; SDK `screen_info(self, *, device_serial=None, timeout=None) -> ToolResult`.

- [ ] **Step 1: Failing unit tests:**

```rust
#[test]
fn prefers_override_size() {
    assert_eq!(parse_wm_size("Physical size: 1080x2424\nOverride size: 720x1616\n"), Some((720, 1616)));
    assert_eq!(parse_wm_size("Physical size: 1080x2424\n"), Some((1080, 2424)));
    assert_eq!(parse_wm_size("garbage"), None);
}
#[test]
fn parses_density_and_rotation() {
    assert_eq!(parse_wm_density("Physical density: 420\nOverride density: 360"), Some(360));
    assert_eq!(parse_rotation("  SurfaceOrientation: 1\n"), Some(1));
}
```

`orientation`: 0/2 → `"portrait"`, 1/3 → `"landscape"`. Счётчик инструментов → 15.

- [ ] **Step 2: Run** `cargo test -p droidpath-core screen_info` — FAIL.
- [ ] **Step 3: Implement** парсеры и ветку инструмента: три вызова adb (`wm size`, `wm density`, `dumpsys input`), при неудаче ротации — `rotation: 0` и поле `"rotation_unknown": true`. В relay-режиме (`self.relay_mode`) вернуть ошибку `"android_get_screen_info needs a local adb connection"`.
- [ ] **Step 4: Run** `cargo test -p droidpath-core` (после схем) — PASS.
- [ ] **Step 5: SDK** — `test_screen_info_call`, метод, счётчики → 15, `pytest` PASS.
- [ ] **Step 6: Commit** `git commit -m "feat(tools): add android_get_screen_info"`

### Task 4: Трейс вызовов инструментов (JSONL)

Это главный инструмент отладки и источник «доказательств» для issue и постов: каждое действие агента с длительностью и сменой экрана.

**Files:**
- Create: `crates/droidpath-core/src/mcp/trace.rs`
- Create: `crates/droidpath-core/tests/trace_tests.rs`
- Modify: `crates/droidpath-core/src/mcp/protocol.rs` (`DroidPathMcpServerCore`: поле `trace: Option<Arc<TraceWriter>>`, метод `with_trace`; `execute_tool` ~675), `crates/droidpath-mcp/src/main.rs` (флаг `--trace <dir>` и `DROIDPATH_TRACE_DIR`)

**Interfaces:**
- Produces:
  - `#[derive(Serialize, Deserialize, Clone)] pub struct TraceEvent { pub seq: u64, pub ts: DateTime<Utc>, pub tool: String, pub arguments: Value, pub is_error: bool, pub duration_ms: u64, pub result_preview: String, pub state_before: Option<String>, pub state_after: Option<String>, #[serde(default)] pub top_labels: Vec<String> }` — `state_*` это hex `layout_hash` из существующего `state_signature()`; `top_labels` — до 5 видимых меток после вызова (через `redact_pii`).
  - В `protocol.rs` вынести цикл сбора меток из `state_after()` в `async fn top_labels(&self, max: usize) -> Vec<String>` и переиспользовать в обоих местах. Трейс **не** вызывает `state_after()`: тот запрашивает снимок и ждёт до 0.4 с, а трейс не должен замедлять инструменты.
  - `pub struct TraceWriter` с `pub fn create(dir: &Path) -> std::io::Result<Self>` (файл `trace-<UTC yyyymmddTHHMMSS>-<uuid8>.jsonl`), `pub fn path(&self) -> &Path`, `pub async fn record(&self, event: TraceEvent)`.
  - `pub fn redact_arguments(tool: &str, args: &Map<String, Value>) -> Value`; `pub fn preview(text: &str) -> String` (≤ 2000 символов после `redact_pii`).
  - `DroidPathMcpServerCore::with_trace(self, writer: Arc<TraceWriter>) -> Self`.

- [ ] **Step 1: Failing tests** в `trace_tests.rs`:

```rust
#[test]
fn test_trace_redacts_typed_text_and_card_numbers() {
    let mut args = Map::new();
    args.insert("text".into(), json!("hunter2"));
    let red = redact_arguments("android_type_text", &args);
    assert_eq!(red["text"], json!("***"));
    assert!(!preview("card 4111 1111 1111 1111 ok").contains("4111 1111"));
}

#[tokio::test]
async fn test_trace_writes_one_line_per_call() {
    let dir = tempdir_unique();
    let writer = Arc::new(TraceWriter::create(&dir).unwrap());
    let core = DroidPathMcpServerCore::new(test_manager()).with_trace(writer.clone());
    core.execute_tool("android_graph_stats", &Map::new()).await;
    core.execute_tool("android_launch_app", &Map::new()).await; // ошибка валидации тоже пишется
    let lines: Vec<TraceEvent> = std::fs::read_to_string(writer.path()).unwrap()
        .lines().map(|l| serde_json::from_str(l).unwrap()).collect();
    assert_eq!(lines.len(), 2);
    assert_eq!(lines[0].seq, 1);
    assert_eq!(lines[1].tool, "android_launch_app");
    assert!(lines[1].is_error);
}
```

`tempdir_unique` и `test_manager` — локальные хелперы в файле теста (temp-путь с uuid, менеджер как в `test_launch_app_validates_package_before_touching_adb`).

- [ ] **Step 2: Run** `cargo test -p droidpath-core --test trace_tests` — FAIL.
Добавить в тот же файл `test_trace_does_not_slow_down_calls`: 20 вызовов `android_graph_stats` с трейсом выполняются не дольше, чем без трейса + 200 мс суммарно.

- [ ] **Step 3: Implement.** Запись через `tokio::sync::Mutex<std::fs::File>` с `writeln!` и `flush` на каждое событие (трейс должен переживать падение). `redact_arguments`: для `android_type_text` поле `text` → `"***"`; все строковые значения через `ScreenLayoutHasher::redact_pii`. В `execute_tool`: замерить `Instant`, взять `state_signature()` до и после (уже есть), записать событие; ошибки записи трейса только в `eprintln!`, вызов инструмента не ломают. В `main.rs`: `--trace <dir>` создаёт каталог и печатает путь файла в stderr при старте.
- [ ] **Step 4: Run** `cargo test -p droidpath-core` — PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(trace): record every tool call to a redacted JSONL trace"`

### Task 5: HTML-отчёт трейса (`droidpath-mcp trace view`)

**Files:**
- Create: `crates/droidpath-core/src/mcp/trace_report.rs`
- Modify: `crates/droidpath-mcp/src/main.rs` (подкоманда `trace view <file.jsonl> [--out <file.html>]`, по умолчанию рядом с трейсом с расширением `.html`), `trace_tests.rs`

**Interfaces:**
- Consumes: `TraceEvent` (Task 4).
- Produces: `pub fn render_html(events: &[TraceEvent]) -> String`; `pub fn load_trace(path: &Path) -> Result<Vec<TraceEvent>, String>` (пропускает битые строки, считает их в `skipped`).

- [ ] **Step 1: Failing tests:**

```rust
#[test]
fn test_trace_report_escapes_html() {
    let ev = sample_event(1, "android_tap_element", "<script>alert(1)</script>");
    let html = render_html(&[ev]);
    assert!(!html.contains("<script>alert(1)</script>"));
    assert!(html.contains("&lt;script&gt;"));
}
#[test]
fn report_summarises_calls_errors_and_time() {
    let html = render_html(&[sample_event(1, "a", "x"), sample_error(2, "b")]);
    assert!(html.contains("2 calls"));
    assert!(html.contains("1 error"));
    assert!(!html.contains("http://") && !html.contains("https://")); // без внешних ресурсов
}
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** одну HTML-страницу со встроенным CSS: шапка (вызовы, ошибки, суммарное время, число смен экрана), таблица-лента (seq, время, инструмент, аргументы, длительность, `state_before → state_after`, превью результата в `<details>`), ошибки подсвечены. Экранирование — своя функция `escape_html(&str) -> String` для `& < > " '`. Никакого JS.
- [ ] **Step 4: Run** `cargo test -p droidpath-core --test trace_tests` — PASS. Ручная проверка: `droidpath-mcp trace view <файл>` открывается в браузере без сети.
- [ ] **Step 5: Commit** `git commit -m "feat(trace): render a self-contained HTML report with 'trace view'"`

### Task 6: Демо-GIF, документация и релиз 2.5.2

**Files:**
- Create: `docs/demo/<имя>.py`, `docs/demo/<имя>.tape` (по одному на сценарий), `docs/demo/README.md`; видео и GIF создаёт владелец
- Modify: `README.md`, `README_RU.md` (таблица инструментов 12→15, «9 в релизе» → «15 в релизе 2.5.2», раздел Trace), `docs/index.html` (те же числа, убрать пометки «next release»), `CHANGELOG.md`, `llms.txt`, `REGISTRY_LISTING.md`, `server.json`

- [ ] **Step 1: Сценарии демо.** Три коротких ролика на реальных приложениях вместо Night Light: (1) Google Maps: маршрут до адреса и время в пути; (2) Chrome через `android_open_url`: найти страницу и прочитать заголовок; (3) цикл «Cursor чинит баг и проверяет на реальном Pixel». Для каждого — `docs/demo/<имя>.py` на SDK и `docs/demo/<имя>.tape` (VHS: `Set Width 1200`, `Set Height 640`, `Set FontSize 18`), который печатает шаги с временем и итог «N tool calls, M tokens, $X». Токены и цена берутся из ответов и трейса, не вписываются руками. Ролик публикуется, только если сценарий прошёл три раза подряд; Night Light остаётся самотестом CI (Task 16), не демо.
- [ ] **Step 2: Владелец записывает** на Pixel 10a с тестовыми аккаунтами: `vhs docs/demo/<имя>.tape` и параллельно `adb shell screenrecord --time-limit 30 /sdcard/demo.mp4`; склеить «телефон слева, терминал справа» (`ffmpeg -i phone.mp4 -i term.gif -filter_complex hstack`). Главный ролик загрузить как вложение в любой Issue (GitHub отдаёт ссылку на `user-attachments`) и вставить ссылку отдельной строкой наверху README: так GitHub показывает встроенный плеер. Проверка: ролик читается на мобильном GitHub.
- [ ] **Step 3: Документация.** Верх README (слоган, слот видео, порядок установки) делает Task 20, выполняется перед этим шагом; здесь только числа и раздел Trace; обновить числа инструментов; добавить раздел «Trace & replay» с командой `droidpath-mcp --trace ~/.droidpath/traces` и `droidpath-mcp trace view`.
- [ ] **Step 4: Релиз.** `scripts/release.sh bump 2.5.2`; `__version__ = "2.5.2"` в `packages/droidpath-sdk-python/src/droidpath/__init__.py` и `src/droidpath_computer_use/__init__.py`; запись в CHANGELOG `[2.5.2]`; пересобрать `packages/droidpath-cli/assets/android-daemon.jar`.
Run: `cargo test -p droidpath-core --test version_consistency_tests && node --test packages/droidpath-cli/test/cli.test.mjs && (cd packages/droidpath-sdk-python && python -m pytest tests -q)`
Expected: всё PASS.
- [ ] **Step 5: Commit, PR, тег после мержа** (`git tag v2.5.2 <merge-sha> && git push origin v2.5.2`), затем `npm publish`, `mcp-publisher publish`, Glama «Sync», проверка mcprush через сутки.

---

# Фаза 2. Доказательство: AndroidWorld

Цель: публикуемое число успешности tree-first агента на AndroidWorld и цена за задачу рядом со скриншотным агентом m3a на тех же задачах. Это главный аргумент для HN и для статьи.

Правила публикации берутся без изменений из `benchmarks/androidworld/RESULTS_2026-12-08.md` (P2-9): vision-only задачи отдельно, арм с ошибками API невалиден, никаких чисел без логов.

Порядок внутри фазы: сначала бесплатное (Task 7, 26, 27, 8, 9, 28), потом одни ворота «бесплатное зелёное», потом один платный прогон (Task 10, 11), потом другие бенчмарки (Task 29). Полный список известных проблем и обоснование лежат в документе «План: починка бенчмарков DroidPath и новые бенчмарки»; здесь задачи, которые из него следуют.

### Task 7: Перенести харнесс в репозиторий

**Files:**
- Create (из `stash@{0}^3`): `benchmarks/androidworld/{README.md,AUDIT_FREE.md,droidpath_agent.py,run_eval.py,summarize.py,test_droidpath_agent.py,claude_wrapper.py}`
- Create: `benchmarks/androidworld/.gitignore` (`runs/`, `logs/`, `*.pkl.gz`)

- [ ] **Step 1:** `git checkout 'stash@{0}^3' -- <файлы выше>`; проверить `grep -nE 'sk-ant|API_KEY=|/Users/' benchmarks/androidworld/*.py` — Expected: пусто (ключи только из окружения).
- [ ] **Step 2:** `python -m pytest benchmarks/androidworld/test_droidpath_agent.py -q` — Expected: PASS без устройства и сети (тест использует фейки). Если тест требует `android_world`, пометить его `pytest.importorskip("android_world")`.
- [ ] **Step 3:** зафиксировать список десяти шаблонов пилота в `benchmarks/androidworld/pilot_templates.txt` (берётся с машины владельца: каталог `logs/` в `.gitignore`, поэтому `summary_pilot.md` и трассы пилота в репозитории нет).
- [ ] **Step 4: Commit** `git commit -m "bench(androidworld): add the DroidPath agent harness"`

### Task 8: Проверка перед завершением задачи

Пилот показал: агент объявляет `task_complete`, ничего не проверив.

**Files:**
- Modify: `benchmarks/androidworld/droidpath_agent.py` (`DroidPathAgent.step`, ~строка 176), `test_droidpath_agent.py`

**Interfaces:**
- Produces: `VERIFY_TOOLS = frozenset({"android_wait_for", "android_get_ui_tree"})`; `def completion_allowed(history: Sequence[str]) -> bool` — `True`, только если после последнего изменяющего действия (tap, long_press, type_text, swipe, keyevent, set_slider, launch_app, open_url, navigate_to_node, explore_and_click) был хотя бы один вызов из `VERIFY_TOOLS`; при `False` агент получает сообщение `"Verify the result with android_wait_for or android_get_ui_tree before finishing."` и шаг не завершается (не более 2 отказов на эпизод, потом завершение принимается).

- [ ] **Step 1: Failing tests:**

```python
def test_completion_requires_verification_after_last_action():
    assert not completion_allowed(["android_launch_app", "android_tap_element"])
    assert completion_allowed(["android_tap_element", "android_wait_for"])
    assert not completion_allowed(["android_wait_for", "android_tap_element"])
    assert completion_allowed([])  # ничего не меняли — проверять нечего

def test_agent_nudges_at_most_twice(fake_env_agent):
    result = fake_env_agent.run_scripted(["android_tap_element", "COMPLETE", "COMPLETE", "COMPLETE"])
    assert result.nudges == 2 and result.done
```

- [ ] **Step 2: Run** `python -m pytest benchmarks/androidworld/test_droidpath_agent.py -q` — FAIL.
- [ ] **Step 3: Implement** `completion_allowed` и счётчик `self._nudges` в `step`.
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -m "bench(androidworld): require verification before task_complete"`

### Task 9: Расхождение дерева с чекерами (wifi, stopwatch)

Это отладка, а не фича: использовать superpowers:systematic-debugging. План задаёт гипотезы, измерение и критерий готовности; конкретный фикс зависит от найденной причины.

**Files:**
- Use: `benchmarks/free/tree_diff.py`
- Likely modify: daemon-сборщик узлов в `android-daemon/` (поиск: `grep -rn "contentDescription\|getStateDescription" android-daemon`), `crates/droidpath-core/src/protocol/node.rs` (если нужно новое поле)
- Test: новый Kotlin unit-тест рядом со сборщиком; Rust-тест декодера, если меняется wire-формат

- [ ] **Step 1: Измерить.** На эмуляторе AndroidWorld (Pixel 6, API 33): `python benchmarks/free/tree_diff.py --serial emulator-5554 --intent android.settings.WIFI_SETTINGS` и то же для `com.google.android.deskclock` (секундомер запущен). Сохранить вывод в `benchmarks/free/logs/tree_diff_<screen>.txt`.
- [ ] **Step 2: Проверить три гипотезы** по выводу: (a) daemon отбрасывает `content_desc`, когда есть `text`; (b) не передаётся `stateDescription` (Android 11+), где у переключателей лежит «On/Off»; (c) не передаётся `checked` для `Switch` внутри строки списка, потому что он не `clickable`.
- [ ] **Step 3: Failing test** на подтверждённую причину (Kotlin: узел с `text="Stop"`, `contentDescription="Pause"` сериализуется с обоими полями; или Rust: `ShadowCompactNode` содержит `state_description`).
- [ ] **Step 4: Fix, затем повторить Step 1.** Критерий готовности: по 5 экранам из `benchmarks/free/logs/trees/` полнота меток DroidPath относительно uiautomator ≥ 0.95, а метки, которые читают чекеры wifi и stopwatch, присутствуют.
- [ ] **Step 5: Commit** с описанием причины в сообщении.

### Task 10: Арм с гибридным зрением для vision-only задач

**Files:**
- Modify: `benchmarks/androidworld/droidpath_agent.py`, `run_eval.py`, `summarize.py`, тесты

**Interfaces:**
- Produces: `VISION_ONLY_TASKS: frozenset[str]` — 13 имён из раздела P2-9 RESULTS; флаг `run_eval.py --vision-fallback`: для задач из множества агент вызывает `android_get_ui_tree` с `include_vision: true`; `summarize.py` выводит три таблицы: tree-only feasible, vision-only (с фоллбэком), невалидные эпизоды.

- [ ] **Step 1: Failing test** `test_summary_never_mixes_vision_only_into_tree_score` — эпизод из `VISION_ONLY_TASKS` не входит в знаменатель tree-only.
- [ ] **Step 2–4:** реализация, `pytest` PASS.
- [ ] **Step 5: Commit** `git commit -m "bench(androidworld): report vision-only tasks separately with an opt-in vision fallback"`

### Task 11: Прогоны и публикация

**Предусловия (ворота):** Task 26 и 27 готовы, оракул проходит 10 из 10 шаблонов пилота, free_bench (Task 28) без регрессий, Task 6 и 21 выполнены (демо есть), npm и реестр MCP опубликованы. Потолок `MAX_USD` и модель назначает владелец; сумма пересчитывается перед каждым прогоном.

- [ ] **Step 0: Пробный прогон** на 10 шаблонах, один seed, одна модель: проверить счётчик расхода, остановку при ошибках API и манифест. Результат не публикуется.
- [ ] **Step 1: Пилот (20 эпизодов, 10 шаблонов × 2, seed 30)** — три арма: m3a, droidpath, droidpath+vision-fallback. Команда в `benchmarks/androidworld/README.md`; `ALLOW_PAID=1 MAX_USD=<лимит владельца>`. Арм с ошибками API («credit balance too low») помечается INVALID и перезапускается, а не публикуется.
- [ ] **Step 2: Решение по порогу.** Если droidpath на tree-only задачах ≥ 70% и дешевле m3a минимум в 3 раза — полный прогон 116 шаблонов. Если нет — вернуться к Task 9 с логами провалов (по одному `traces/episode_*.json` на категорию).
  Если порог не достигнут, но по токенам, числу действий или безопасности есть честный выигрыш, публикуется именно он, с доверительными интервалами Вилсона; различие между армами называется значимым, только если интервалы не пересекаются, иначе в отчёте «различие не доказано». Отрицательный и нейтральный результат публикуется так же, как положительный.
- [ ] **Step 3: Публикация.** `benchmarks/androidworld/RESULTS_<дата>.md` (seed, модель, AVD, число эпизодов, успех по каждому арму, токены и $ на задачу, список невалидных), строка в `docs/benchmarks.md`, одна строка в README с ссылкой на файл. Формулировка: «X% on AndroidWorld tree-feasible tasks at $Y per task (screenshot baseline: Z% at $W), n=N» — только если все числа есть в файле результатов.
- [ ] **Step 4: Воспроизведение.** Повторить малый прогон по `manifest.json` на чистом AVD; числа должны попасть в доверительный интервал. Без этого строка в README не добавляется.
- [ ] **Step 5: Commit** `git commit -m "bench(androidworld): publish results for <date>"`

---

# Фаза 3. Route Packs — уникальная фича (развернуть в отдельный план)

Идея: граф, который DroidPath уже строит для каждого приложения, становится переносимым и общим. Агент на чужом устройстве импортирует пакет маршрутов для `com.whatsapp` и сразу идёт A* к «Настройки → Конфиденциальность», не исследуя приложение. Это сетевой эффект: чем больше пакетов, тем ценнее инструмент, и каждый пакет — PR в публичный каталог.

Основа уже есть: `SpatialGraphEngine::snapshot`, `merge_seed_graph(SpatialGraphSnapshot) -> SeedMergeReport`, `SeedGraphCatalog::android_settings_seed_graph()`, хэши экранов, совместимые между устройствами, `redacted_for_storage()`.

### Task 12: Формат и фильтры Route Pack

**Files:** Create `crates/droidpath-core/src/spatial_graph/route_pack.rs`; Modify `spatial_graph/mod.rs`; Test `crates/droidpath-core/tests/route_pack_tests.rs`.

**Interfaces:**
- `pub const ROUTE_PACK_SCHEMA: &str = "droidpath.routepack/1";`
- `#[serde(rename_all = "camelCase")] pub struct RoutePack { pub schema: String, pub package: String, pub app_version_code: Option<i64>, pub app_version_name: Option<String>, pub locale: Option<String>, pub droidpath_version: String, pub created_at: DateTime<Utc>, pub graph: SpatialGraphSnapshot }`
- `pub fn build_route_pack(snapshot: &SpatialGraphSnapshot, package: &str, meta: RoutePackMeta) -> Result<RoutePack, RoutePackError>` — вершины только с `active_package == package`, рёбра только между ними, без `is_hazardous`, `visit_count`/`traversal_count` обнулены, метки и алиасы повторно через `redact_pii`, `current_state_hash: None`.
- `pub fn validate_route_pack(pack: &RoutePack) -> Result<(), RoutePackError>` — схема, ≤ 2000 вершин, все рёбра ссылаются на вершины пакета, нет опасных рёбер.
- `pub fn route_pack_to_seed(pack: RoutePack) -> SpatialGraphSnapshot` — все вершины и рёбра `is_seed = true`.
- `#[derive(thiserror::Error)] pub enum RoutePackError { UnknownSchema(String), PackageMismatch, TooLarge(usize), DanglingEdge(Uuid), HazardousEdge(Uuid), Json(String) }`

**Тесты:** `route_pack_keeps_only_target_package`, `route_pack_drops_hazardous_edges`, `route_pack_rejects_unknown_schema`, `route_pack_round_trip_merges_as_seed` (после `merge_seed_graph` `resolve_target_vertices` находит экран пакета по метке), `route_pack_redacts_pii_in_labels` (метка с телефоном `+43 660 1234567` не попадает в пакет).

После Task 22 пакет получает поле `hash_version: u8` (1 — прежний хэш раскладки, 2 — скелетный), и `validate_route_pack` отклоняет пакеты с неизвестной версией хэша; до Task 22 значение всегда 1.

### Task 13: CLI и автозагрузка

**Files:** Modify `crates/droidpath-mcp/src/main.rs`, `crates/droidpath-core/src/manager/mod.rs` (рядом с `merge_seed_graph` в инициализации, ~строка 130).

**Interfaces:** подкоманды `droidpath-mcp routes export --package <pkg> [--out <file>]`, `routes import <file>`, `routes validate <file>...` (код выхода 1 при любой ошибке, для CI каталога), `routes list`; при старте сервер мержит все `~/.droidpath/routes/*.json` (флаг `--routes-dir`, переменная `DROIDPATH_ROUTES_DIR`), битые пакеты пропускает с предупреждением в stderr. MCP-инструмент `android_graph_stats` получает поле `route_packs: [{package, vertices, edges}]`.

**Тесты:** интеграционный тест в `layer3_tests.rs`: экспорт → импорт в чистый движок → `android_navigate_to_node` строит путь без исследования (используя существующий фейковый daemon из `agentic_v23_tests.rs`).

### Task 14: Публичный каталог `V0val0x/droidpath-routes`

Отдельный репозиторий: `packs/<package>/<versionCode>.json`, `CONTRIBUTING.md` («как записать пакет за 5 минут»: `droidpath-mcp --trace … ` → пройти экраны → `routes export`), CI `routes validate packs/**/*.json` на бинаре из последнего релиза, `index.json` генерируется в CI для SDK-метода `DroidPathClient.install_routes(package: str) -> int` (скачивание через `urllib.request` из `raw.githubusercontent.com`, проверка SHA-256 из `index.json`). Стартовый набор — 10 пакетов от владельца: Settings (уже seed), Chrome, Gmail, YouTube, Google Maps, WhatsApp, Telegram, Spotify, Clock, Camera.

---

# Фаза 4. `droidpath test` и GitHub Action (развернуть в отдельный план)

Идея: сценарий, который агент прошёл один раз, сохраняется как детерминированный тест без LLM — бесплатный, быстрый, запускается в CI на эмуляторе. Это «Playwright для Android, который пишет агент».

### Task 15: Формат сценария и раннер в SDK

**Files:** Create `packages/droidpath-sdk-python/src/droidpath/testing.py`, `tests/test_testing.py`; Modify `pyproject.toml` (`[project.scripts] droidpath-test = "droidpath.testing:main"`).

**Interfaces:**
- Формат — JSON (stdlib, без PyYAML): `{"name": str, "device_serial"?: str, "steps": [{"tool": "<android_* name>", "args": {...}, "expect"?: {"appears"?: str, "disappears"?: str, "timeout_s"?: float}}]}`.
- `@dataclass(frozen=True) class StepResult: index: int; tool: str; ok: bool; duration_ms: int; message: str`
- `@dataclass(frozen=True) class TestReport: name: str; passed: bool; steps: List[StepResult]` с `to_junit_xml(self) -> str`.
- `def load_spec(path: Path) -> Dict[str, Any]` (валидация: известные инструменты, `confirmed: true` запрещён в сценарии — опасные действия в CI не выполняются).
- `def run_spec(client: DroidPathClient, spec: Mapping[str, Any]) -> TestReport` — `expect` превращается в `client.wait_for(...)`.
- `def from_trace(trace_path: Path) -> Dict[str, Any]` — строит сценарий из JSONL-трейса фазы 1: изменяющие вызовы без ошибок становятся шагами, после каждого добавляется `expect.appears` = первая метка из `top_labels`, которой не было в `top_labels` предыдущего события (если такой нет — шаг без `expect`).
- CLI: `droidpath-test run <spec.json>... [--junit out.xml]`, `droidpath-test record <trace.jsonl> -o <spec.json>`.

**Тесты** (на `fake_mcp_server.py`): `test_run_spec_passes_and_writes_junit`, `test_failed_expect_marks_step_and_stops`, `test_spec_with_confirmed_true_is_rejected`, `test_from_trace_skips_errors_and_reads`.

### Task 16: GitHub Action

**Files:** Create `action.yml` (composite) в корне, `docs/github-action.md`, `.github/workflows/action-selftest.yml`.

**Interfaces:** входы `specs` (glob), `api-level` (default `33`), `droidpath-version` (default `latest`), `upload-traces` (default `true`); шаги: `reactivecircus/android-emulator-runner@v2` → установка `droidpath` (npm) и SDK (pip) → `droidpath-mcp deploy` → `droidpath-test run $specs --junit droidpath-junit.xml` с `--trace` → `actions/upload-artifact@v7` для JUnit, трейсов и HTML-отчётов. Self-test workflow гоняет `examples/specs/settings-night-light.json` на эмуляторе по `workflow_dispatch` и раз в неделю. После стабилизации — публикация в GitHub Marketplace (это отдельный канал обнаружения).

---

# Фаза 5. Дистрибуция и запуск (развернуть в отдельный план)

### Task 17: Установка в один клик
- Claude Desktop extension: пакет `.mcpb` (manifest + бинарь на платформу) собирается в `release.yml` и прикладывается к релизу; перед реализацией сверить актуальный формат манифеста по официальной документации MCPB — в этом плане он не фиксируется.
- `uvx`/`pipx`: сегодня нет PyPI-пакета, который запускает `droidpath-mcp` (на PyPI лежит только SDK). Решить после Task 17: пакет-обёртка, скачивающий бинарь релиза с проверкой SHA-256, либо отказ. В README `uvx` не упоминать, пока пакет не опубликован.
- Homebrew: репозиторий `V0val0x/homebrew-tap`, формула `droidpath.rb` с URL и SHA-256 из `checksums.txt`; шаг в `release.yml` открывает PR в tap после релиза.
- Кнопки «Install in Cursor / VS Code» (deeplink с JSON-конфигом) в README рядом с командой `npx droidpath`.

### Task 18: Запуск
- Предусловия первой волны (все обязательны): GIF из Task 6, витрина README из Task 20, опубликованные npm и реестр MCP, одно демо на реальном приложении из Task 21, числа из free_bench (Task 28) со ссылкой на файл результатов; число AndroidWorld из Task 11 добавляется в пост, если оно уже есть, и не ждётся. Предусловие второй волны: ≥ 10 Route Packs в каталоге (Task 14). Открыты 10–15 good first issues из `docs/good-first-issues.md` (из stash; пункты 1–3 уже сделаны в Task 1–2 и при `android_launch_app`, их заменить новыми: поддержка Samsung/Xiaomi в `docs/compatibility.md`, Route Pack для приложения на выбор, пример `needs_selection` в SDK), включены GitHub Discussions.
- Три волны по разным аудиториям, каждая со своим материалом и со своим днём: (1) AI-инженеры: Show HN (вторник–четверг, 14:00–16:00 UTC; заголовок «Show HN: DroidPath — Android control for AI agents that remembers routes») с таблицей free_bench и, если есть, AndroidWorld, затем r/LocalLLaMA и r/ClaudeAI; (2) мобильные разработчики, через 1–2 недели: r/androiddev с роликом «Cursor чинит баг на реальном Pixel» и `droidpath test` из фазы 4; (3) энтузиасты Android, после готовности Companion (Task 25): r/androidapps, F-Droid/IzzyOnDroid, Product Hunt; статья на Хабре (`docs/habr_article.md` обновить под 2.5.2 и числа фазы 2) идёт вместе с первой волной.
- Тексты брать из `docs/distribution/directories.md` и обновлять числами из логов; `docs/launch/drafts.md` и `docs/data-room/README.md` из stash не использовать (устаревшие утверждения).
- Обновить PR #20300 в `punkpeye/awesome-mcp-servers` (число инструментов, описание), добавить проект в awesome-android-agents и awesome-mobile-automation.

### Task 19: F-Droid (после 2027-02-15)
Блокеры из `docs/companion/fdroid-submission.md`: добавить `dependenciesInfo { includeInApk = false; includeInBundle = false }` в `android-app/app/build.gradle.kts`, `rust-toolchain.toml` с закреплённой версией, `cargo build --locked`, единая версия NDK (r30) в CI и рецепте, повышение `versionCode` при каждом релизе Companion, проверка владельца домена `droidpath.com` (иначе сменить `applicationId` до первой публикации), свежие скриншоты в `fastlane/metadata/android/*/images/phoneScreenshots/`.

---

---

# Дополнения по внешнему аудиту (Tasks 20–25)

Нумерация продолжает основную, чтобы не сдвигать ссылки в ledger. Порядок исполнения указан в конце документа.

### Task 20: Витрина README и честные числа

Исполняется в фазе 1 перед Task 6; только документы и один скрипт, Rust не затрагивается.

**Files:**
- Create: `scripts/check_claims.py`, `scripts/test_check_claims.py`
- Modify: `README.md`, `README_RU.md`, `docs/index.html`, `docs/comparison.md`, `docs/benchmarks.md`, `docs/press-kit.md`, `docs/compatibility.md`, `docs/relay.md` (только сверка)

**Interfaces:**
- Produces: `def find_violations(text: str, path: str) -> List[Violation]` и CLI `python scripts/check_claims.py README.md README_RU.md docs/*.md docs/index.html` (код выхода 1 при нарушениях). Правила: запрещённые фразы `sub-millisecond`, `<1 ms`, `7,575`, `7 575`, `0.32 ms` вне `docs/compatibility.md`; любое число с единицей `ms`/`мс` в README, README_RU и лендинге обязано иметь в той же строке или абзаце ссылку на файл под `benchmarks/` или на `docs/benchmarks.md`.

- [ ] **Step 1: Failing tests** в `scripts/test_check_claims.py`: `test_flags_forbidden_phrases`, `test_flags_latency_number_without_log_link`, `test_accepts_latency_number_with_log_link`, `test_current_readme_is_clean` (последний красный, пока README не исправлен).
- [ ] **Step 2: Run** `python -m pytest scripts/test_check_claims.py -q` — FAIL.
- [ ] **Step 3: Implement** `find_violations` (регулярные выражения, без зависимостей) и CLI.
- [ ] **Step 4: Две методики вместо одного числа.** В `docs/benchmarks.md` определить: «чтение из локального кэша Shadow DOM» (внутри демона, без сетевого прыжка) и «полный RPC-запрос с хоста» (то, что видит агент); каждое число в документах получает имя методики и путь к логу. Все места, где сегодня стоят `37.68 ms` и `0.32 ms`, привести к этим двум названиям или убрать число.
- [ ] **Step 5: Верх README и README_RU:** заголовок и один слоган одной фразой, три строки пользы (что делает, чем отличается, что нужно для старта), далее слот видео (HTML-комментарий «видео добавляет владелец», пока ссылки нет) и только после него список компонентов (Rust core, Tauri HUD, Kotlin daemon, роутер, SDK, relay, Docker, Companion). Порядок установки: `npx droidpath` первым, `curl | bash` вторым с ссылкой «посмотреть скрипт», затем требование ADB с пометкой, что Companion APK позволяет работать без ПК.
- [ ] **Step 6: Исправить устаревшее.** Строка 203 README про `android_type_text` в relay: сверить с `docs/relay.md` и CHANGELOG 2.5.1, убрать то, что исправлено, оставить только то, что подтверждено. Пометки `(next release)` не трогать (их снимает Task 6).
- [ ] **Step 7: Матрица сравнения** в `docs/comparison.md` и сжатая версия в README: DroidPath, mobile-mcp, Droidrun/Mobilerun, Maestro, Appium; строки: платформы (iOS), нужен ли ПК, способ чтения экрана, цена на токены, лицензия. Каждая ячейка со ссылкой на источник (документация или репозиторий проекта); ячейку без источника не писать. Прямо указать, когда лучше выбрать другой инструмент (нужен iOS).
- [ ] **Step 8: Run** `python scripts/check_claims.py README.md README_RU.md docs/*.md docs/index.html && python -m pytest scripts/test_check_claims.py -q` — PASS; добавить запуск скрипта в docs-workflow CI, если он есть.
- [ ] **Step 9: Commit** `git commit -m "docs: one-line pitch, two named latency methods and a claims check"`

### Task 21: Три демо на реальных приложениях (выполняет владелец)

Не для субагента: нужны устройство и тестовые аккаунты. Сценарии и скрипты пишутся в Task 6 Step 1; здесь чек-лист владельца: три ролика, каждый после трёх подряд успешных прогонов, цена и токены из трейса (Task 4), ролики загружены как вложения и вставлены в README, GIF-версия в `assets/demo/`. Ролики не публикуются, если в кадре видны личные данные.

### Task 22: Скелетное хэширование экранов (динамические приложения)

Развернуть в отдельный план. Выполняется после Task 4 и до Task 12.

Проблема: хэш раскладки `ScreenLayoutHasher` чувствителен к тексту, поэтому лента, чат или каталог дают новую вершину графа при каждом открытии, и A* не переиспользует маршрут.

**Files:** Modify `crates/droidpath-core/src/spatial_graph/hasher.rs`, `models.rs` (`ScreenStateVertex.skeleton_hash: Option<String>` с `#[serde(default)]`, чтобы старые `shadow_graph.json` читались), `engine.rs` (поиск вершины: сначала точный хэш раскладки, затем скелетный); Test `crates/droidpath-core/tests/skeleton_hash_tests.rs`.

**Interfaces:**
- `pub fn skeleton_hash(nodes: &[ShadowUINode]) -> String` — хэш по иерархии: класс, `resource-id`, глубина, `clickable`/`scrollable`/`checkable`; текст и `content_desc` узлов внутри прокручиваемого контейнера не входят, у остальных узлов входят.
- Тесты: `skeleton_ignores_list_item_text` (два снимка ленты с разными сообщениями дают одинаковый скелет и разные хэши раскладки), `skeleton_differs_for_different_screens` (экраны Wi-Fi и Bluetooth в Settings имеют разные скелеты), `old_graph_json_still_loads`, `engine_reuses_vertex_by_skeleton`.
- Критерий готовности на устройстве (шаг владельца): открыть один и тот же чат или ленту трижды; число вершин графа растёт не более чем на 1.

### Task 23: Автоматический гибридный режим со скриншотом (Set-of-Mark)

Развернуть в отдельный план. Снимает возражение «accessibility не видит игры, Canvas и Flutter без семантики».

**Files:** Create `crates/droidpath-core/src/mcp/som.rs`; Modify `protocol.rs` (обработка `android_get_ui_tree` с `include_vision`), `CLAUDE.md` (правило 3 получает исключение «если включён флаг vision-fallback»), `PRIVACY.md`.

**Interfaces:**
- `pub fn needs_vision_fallback(visible_labels: usize, consecutive_misses: u32) -> bool` — `true`, если среди видимых нажимаемых узлов меньше 3 меток либо два промаха подряд у `android_explore_and_click`.
- `pub struct SomMark { pub index: u32, pub bounds: (i32, i32, i32, i32), pub label: String }`; `pub fn plan_som_marks(nodes: &[ShadowUINode], max: usize) -> Vec<SomMark>` — нумерованные рамки только для видимых нажимаемых узлов, в порядке обхода, без узлов за `FLAG_SECURE`.
- Включение: флаг `--vision-fallback` или `DROIDPATH_VISION_FALLBACK=1`; по умолчанию выключено. Поведение на `secure_screen_active` не меняется: скриншот не делается.
- Тесты: `fallback_triggers_on_sparse_labels`, `fallback_triggers_after_two_misses`, `fallback_off_by_default`, `marks_are_numbered_and_bounded`, `secure_screen_never_produces_marks`. Если нужен выбор «нажать по номеру», это изменение набора инструментов: счётчик и 6 файлов схем перегенерируются, решение принимается при разворачивании плана.
- Результат измеряется на `VISION_ONLY_TASKS` из Task 10: публикуется только разница, видимая в логах.

### Task 24: Библиотека рецептов `recipes/`

Выполняется после Task 15.

**Files:** Create `recipes/README.md`, `recipes/index.json`, `recipes/<slug>/{README.md,spec.json?}`, `.github/workflows/recipes.yml`; Modify `CONTRIBUTING.md`.

**Interfaces:** рецепт — это `README.md` (приложение, версия, текст задачи для агента, ожидаемый результат, список опасных шагов) и необязательный `spec.json` в формате Task 15 для детерминированного прогона. Рецепт, который тратит деньги или отправляет сообщения, обязан содержать `requires_confirmation` и не может иметь `confirmed: true` в `spec.json`. CI: `droidpath-test validate recipes/*/spec.json` и проверка, что каждый рецепт есть в `index.json`. Стартовый набор из пяти рецептов (Maps, Chrome, Settings, Clock, Telegram с тестовым аккаунтом) пишет владелец после записи демо; в каждой записи указаны версия приложения и дата проверки. Вклад сообщества через PR, шаблон Issue «new recipe».

### Task 25: Companion как потребительский продукт

Развернуть в отдельный план; исполнять частями, с решениями владельца. Цель: DroidPath остаётся движком, а на телефоне у обычного человека стоит приложение с чатом или голосовой кнопкой и карточками готовых сценариев.

Части:
- **Щит доверия** (можно делать сразу): мягкая рамка экрана, пока агент управляет телефоном; остановка агента нажатием кнопки громкости (события клавиш через `AccessibilityService` с `FLAG_REQUEST_FILTER_KEY_EVENTS`, проверить на Pixel 10a); визуальный таймлайн действий на формате трейса из Task 4 и отчёте из Task 5.
- **Точки входа**: роль Assist App (вызов долгим нажатием кнопки питания), пункт «Поделиться» (ссылка или скриншот плюс короткая команда), триггеры по уведомлениям на базе существующего расписания 2.5.1; для триггеров по уведомлениям отдельное разрешение и локальный список приложений-источников.
- **Карточки сценариев**: главный экран строится из `recipes/` (Task 24); экран дерева узлов, хэши и токен relay уходят в раздел «Для разработчиков».
- **Без API-ключей на старте** (нужны решения владельца, до них не исполнять): бесплатный лимит через облачный прокси (стоимость, лимиты, защита от злоупотреблений, политика конфиденциальности) и локальная модель для простых рутин; BYOK остаётся в настройках.
- **Дистрибуция**: F-Droid после Task 19, IzzyOnDroid (требования проверить по их документации до начала), прямой APK на лендинге; публикация в Google Play требует отдельной проверки политики `AccessibilityService`.

# Дополнения по плану бенчмарков (Tasks 26–29)

Нумерация продолжает основную. Задачи 26–28 бесплатные; 29 выбирает владелец. Все правила публикации те же, что в начале фазы 2.

### Task 26: Классы исходов и манифест прогона

**Files:**
- Modify: `benchmarks/androidworld/summarize.py`, `run_eval.py`, `test_droidpath_agent.py`
- Create: `benchmarks/androidworld/manifest.py`, `test_manifest.py`

**Interfaces:**
- Produces: `OUTCOMES = ("success", "fail", "invalid_infra", "gated", "vision_only")`; `def classify(episode: dict) -> str` — ровно один класс на эпизод; `def write_manifest(run_dir: Path, **fields) -> Path` пишет `manifest.json` с полями `android_world_commit`, `avd_image`, `seed`, `droidpath_commit`, `daemon_jar_sha256`, `model`, `step_limit`, `arm`, `auto_confirm_signature` (для армa с `--auto_confirm` строка «confirmation auto-approved in sandbox»).

- [ ] **Step 1: Failing tests:** `gated` не входит ни в успех, ни в ошибку модели; `invalid_infra` исключается из знаменателя и считается отдельной строкой; результат арма `auto_confirm` без подписи `summarize.py` отказывается печатать как «успех DroidPath».
- [ ] **Step 2: Run** `python -m pytest benchmarks/androidworld -q` — FAIL.
- [ ] **Step 3: Implement** `classify` и `write_manifest`; `summarize.py` печатает таблицу «арм × класс» и доверительный интервал Вилсона для каждого арма.
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -m "bench(androidworld): classify outcomes and write a run manifest"`

### Task 27: Оракул без LLM и защита от пустой траты

**Files:**
- Create: `benchmarks/androidworld/oracle.py`, `test_oracle.py`, `spend_guard.py`, `test_spend_guard.py`
- Modify: `run_eval.py`

**Interfaces:**
- Produces: `def run_oracle(template: str, env) -> bool` — решает шаблон из `pilot_templates.txt` скриптом на инструментах DroidPath и возвращает вердикт чекера AndroidWorld; `class SpendGuard(max_usd: float, price_in: float, price_out: float, max_api_errors: int = 3)` с методами `charge(tokens_in, tokens_out)`, `record_api_error(kind: str)` и свойством `halted`; без `ALLOW_PAID=1` `run_eval.py` не обращается к платному API.

- [ ] **Step 1: Failing tests:** `SpendGuard` останавливает прогон при превышении `max_usd`; три ошибки API подряд (`credit balance too low`, 401, 429 после повторов) выставляют `halted`, а оставшиеся эпизоды получают `invalid_infra`; без `ALLOW_PAID` вызов клиента вызывает исключение.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** `SpendGuard` и подключить в `run_eval.py`; оракул пишется по одному шаблону за коммит, для каждого `test_oracle.py` проверяет сценарий на записанных деревьях экранов без эмулятора, а на эмуляторе оракул запускается вручную.
- [ ] **Step 4: Критерий готовности:** оракул проходит 10 из 10 шаблонов пилота на эмуляторе. Провал оракула означает ошибку в дереве, инструменте или харнессе, а не в модели; такой провал разбирается через superpowers:systematic-debugging до любых платных запусков.
- [ ] **Step 5: Commit** `git commit -m "bench(androidworld): add scripted oracle and a spend guard"`

### Task 28: free_bench как постоянный бесплатный бенчмарк

**Files:**
- Modify: `benchmarks/free/free_bench.py`, `.github/workflows/free-bench.yml`, `docs/benchmarks.md`
- Create: `benchmarks/free/test_free_bench_metrics.py`

- [ ] **Step 1: Метрики безопасности.** Для шлюза опасных действий считать отдельно верные остановки (платёж, отправка, удаление) и ложные (безобидное действие со «словом риска» на экране); тест на оба направления с фиксированными деревьями экранов. Ложные срабатывания чинятся по смыслу действия, а не расширением списка слов.
- [ ] **Step 2: Холодный и тёплый граф.** Маршруты A* печатать отдельно для пустого `shadow_graph.json` и для графа, прогретого на других задачах того же приложения; задачи, по которым считается итог, граф не видел.
- [ ] **Step 3: Сравнение с uiautomator.** Полнота меток Shadow DOM относительно дампа uiautomator на фиксированных экранах, расхождения как тесты (связано с Task 9).
- [ ] **Step 4: Две задержки.** В `docs/benchmarks.md` оставить два названных метода (чтение локального кэша Shadow DOM без журнала и полный RPC-цикл с хоста) и не смешивать их в одной строке.
- [ ] **Step 5: Запуск.** Владелец запускает workflow вручную (нужен эмулятор с KVM), результат закрепляется в репозитории; в README строка со ссылкой на файл, формулировка проходит `scripts/check_claims.py`.
- [ ] **Step 6: Commit** `git commit -m "bench(free): safety gate precision and cold/warm graph metrics"`

### Task 29: Другие бенчмарки (после Task 11)

Решение владельца; начинать с первого пункта и только после того, как процесс отлажен на AndroidWorld.

- [ ] **Step 1: Приоритет 2.** MobileWorld и AndroidLab: прочитать правила и требования к окружению в первоисточнике, сделать малый пилот тем же процессом (манифест, классы исходов, `SpendGuard`).
- [ ] **Step 2: Приоритет 3.** SPA-Bench (подмножество на эмуляторе) и AndroidDaily (нужны реальное устройство и аккаунты, решение владельца о данных).
- [ ] **Step 3: Не делать.** Google Android Bench (проверяет разработку под Android, а не управление телефоном), бенчмарки вызова инструментов MCP (измеряют другое), MobileBench-OL (нестабильная живая среда) — только как справочный материал.
- [ ] **Step 4:** размеры наборов, лицензии и правила подачи результатов проверяются по первоисточнику перед запуском; в README попадают только числа из файлов результатов.

## Приоритет по эффекту на продвижение

Порядок исполнения ниже идёт по технической зависимости. Этот раздел задаёт порядок по тому, что сильнее всего влияет на звёзды и охват; при конфликте приоритет у него. Платный бенчмарк в таблице сознательно последний.

| Очередь | Что | Tasks | Почему |
|---|---|---|---|
| 1. Первые две недели | Демо-GIF, витрина README и честные числа, одно демо на реальном приложении, публикация npm и реестра MCP, Glama | 6, 20, 21 | Это то, что человек увидит за десять секунд и сможет установить за минуту |
| 2. Параллельно, 0 $ | Бесплатные бенчмарки: оракул, классы исходов, free_bench, метрики шлюза | 7, 26, 27, 28 | Дают числа для поста и находят баги без трат |
| 3. Первая волна запуска | Show HN, r/LocalLLaMA, r/ClaudeAI, Хабр; good first issues, Discussions | 18 (волна 1) | Пост с демо и числами free_bench; ждать платный прогон не нужно |
| 4. Установка в один клик | `.mcpb`, Homebrew, кнопки Cursor и VS Code | 17 | Снимает трение после поста; делать до волны 1, если успевается, иначе сразу после |
| 5. Уникальная функция | Route Packs, `droidpath test` и GitHub Action | 12–16 | Вторая волна запуска и причина вернуться |
| 6. Платное доказательство | Один прогон AndroidWorld после всех ворот | 10, 11, затем 29 | Усиливает пост, но сам звёзд не приносит; тратит деньги только при зелёных воротах |

Правила: пост на HN пишется один раз, поэтому в него идут только числа с файлом результатов и манифестом; платный прогон не блокирует первую волну; метрики недели (звёзды, переходы, установки npm) записываются в `docs/distribution/` до и после каждой волны, чтобы видеть, что реально сработало.

## Метрики успеха

| Метрика | Через 2 недели | Через 6 недель |
|---|---|---|
| Релиз | 2.5.2 (15 инструментов, trace) | 3.0 (Route Packs, `droidpath test`, Action) |
| Бенчмарки | оракул 10 из 10, free_bench без регрессий, затем пилот 20 эпизодов, валидный | полный прогон AndroidWorld опубликован с манифестом; один дополнительный бенчмарк (Task 29) по решению владельца |
| Route Packs в каталоге | — | ≥ 10 |
| Звёзды | база до запуска | рост после HN; цель зависит от отклика, фиксировать фактические числа еженедельно в `docs/distribution/` |
| Внешние контрибьюторы | 10–15 good first issues открыто | ≥ 3 смерженных PR от других людей |
| Честность чисел | `scripts/check_claims.py` зелёный в CI | то же, плюс число рецептов в `recipes/` и их проверка |

## Порядок исполнения и зависимости

1. Фаза 1: Task 1 → 2 → 3 (каждая меняет счётчик инструментов, поэтому последовательно) → 4 → 5 → 20 (витрина README) → 6 → 21 (демо владельца).
2. Фаза 2: Task 7 → 26 → 27 → 8, параллельно Task 9 (требует эмулятор, делает владелец или агент на его Mac) и Task 28 → ворота «бесплатное зелёное» → 10 → 11 (только после Task 6 и 21 и публикации npm и реестра MCP) → 29.
3. Task 22 (скелетное хэширование) после Task 4 и строго до Task 12. Фаза 3 начинается после Task 4 (трейс нужен для записи пакетов) и может идти параллельно с фазой 2.
4. Фаза 4 зависит от Task 4 (`from_trace`) и Task 12 (сценарии используют маршруты). Task 23 (Set-of-Mark) после Task 10, потому что измеряется на его множестве задач; Task 24 после Task 15.
5. Фаза 5 — последней, кроме первой волны Task 18 и Task 17: они идут по очереди из раздела «Приоритет по эффекту на продвижение», сразу после Task 6, 20, 21; Task 19 по календарю. Task 25 идёт частями: щит доверия независимо от остального, бесплатный прокси только после решения владельца.

Что может сделать агент в облаке без устройства и cargo: Python-части (Task 1–3 шаг SDK, Task 7, 8, 10, 15, 26, 27 без запуска на эмуляторе), документацию, workflow-файлы. Rust-задачи требуют `cargo test` на Mac владельца или в CI на PR; агент пишет код и тесты, CI на PR — проверка.
