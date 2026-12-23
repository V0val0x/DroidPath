# Resume and CV lines

Status: draft for the owner. Every line below can be checked in this repository. Pick 3 to 5 for one CV, do not list all.

Counts come from commands you can rerun (they count test functions, they are not pass rates and not coverage):

- Rust: `grep -rE '#\[(tokio::)?test' crates --include='*.rs' | wc -l` gives 231
- Python: `grep -rE '^\s*(async )?def test_' packages benchmarks scripts --include='*.py' | wc -l` gives 329
- Kotlin: `grep -rE '@Test' android-daemon android-app --include='*.kt' | wc -l` gives 117
- Size: `find crates -name '*.rs' | xargs cat | wc -l` gives about 39,000 lines of Rust; the same for `android-daemon` and `*.kt` gives about 7,200 lines of Kotlin.

Re-run these before sending a CV; the numbers move with every commit.

## English options

1. Built DroidPath, an open source (MIT) MCP server that lets AI agents control Android phones through the accessibility tree instead of screenshots: Rust core, Kotlin on-device service, Python SDK and Node.js CLI, 15 tools. github.com/V0val0x/DroidPath
2. Designed a safety layer for agent-controlled phones: payments, sends and deletes return `requires_confirmation` and stop until a person approves; password fields are masked on the device and secure screens pause the agent. Wrote an audit of the gate's known gaps (docs/audit-2026-12-23.md).
3. Maintain a suite of about 680 automated test functions across Rust, Python and Kotlin (231, 329 and 117 test functions respectively) for a multi-language project, with CI on GitHub Actions.
4. Measured, not assumed: a screen read took 37.68 ms on a Pixel 10a against 704.4 ms for an adb screenshot; the log and method are in the repository (docs/benchmarks.md).
5. Built an evaluation harness around AndroidWorld and ran a controlled pilot on my own harness (not the public leaderboard): on 18 of 116 task templates with the same model in both arms, DroidPath solved 50 of 54 episodes and a screenshot agent 46 of 52, at an estimated $0.04 against $0.34 per episode.
6. Found and fixed faults in my own benchmark harness after a 0 of 20 first pilot, published the invalid result and the diagnosis instead of hiding it, and documented the repair (benchmarks/androidworld).
7. Shipped releases to GitHub, PyPI, npm and the MCP Registry (release 2.6.0), with a changelog, a security policy and an install script that verifies SHA-256 of every binary.

<!-- CLAIM-SLOT: token comparison result goes here -->

(If the owner's session adds a verified comparison, it goes in as its own line here, with the data and the date, and the placeholder above is removed.)

## Русские варианты

1. Разработал DroidPath — open source (MIT) MCP-сервер, который позволяет ИИ-агентам управлять телефоном на Android через дерево доступности, а не скриншоты: ядро на Rust, сервис на Kotlin на устройстве, Python SDK и CLI на Node.js, 15 инструментов. github.com/V0val0x/DroidPath
2. Спроектировал защитный слой для агентов, управляющих телефоном: оплаты, отправка и удаление возвращают `requires_confirmation` и ждут человека; поля паролей маскируются на устройстве, на защищённых экранах агент встаёт на паузу. Составил аудит известных пробелов фильтра (docs/audit-2026-12-23.md).
3. Поддерживаю набор из около 680 автотестов на Rust, Python и Kotlin (231, 329 и 117 тестовых функций) для многоязычного проекта, CI на GitHub Actions.
4. Измерил, а не предположил: чтение экрана заняло 37,68 мс на Pixel 10a против 704,4 мс для скриншота через adb; лог и метод лежат в репозитории (docs/benchmarks.md).
5. Собрал стенд оценки на базе AndroidWorld и провёл контрольный пилот на собственном стенде (не публичная таблица лидеров): на 18 из 116 шаблонов задач, с одной моделью в обеих группах, DroidPath решил 50 из 54 эпизодов, агент на скриншотах — 46 из 52, по оценке 0,04 против 0,34 доллара за эпизод.
6. Нашёл и исправил ошибки в собственном стенде после первого пилота 0 из 20, опубликовал недействительный результат и разбор вместо того, чтобы скрыть его.
7. Выпускал релизы на GitHub, PyPI, npm и в MCP Registry (релиз 2.6.0), с журналом изменений, политикой безопасности и установщиком, который проверяет SHA-256 каждого файла.

## How to describe the benchmark work honestly

Say: "I built an evaluation harness and a pilot comparison on 18 of the 116 AndroidWorld task templates on my own harness. With the same model, DroidPath solved 50 of 54 episodes and a screenshot agent 46 of 52; the estimated cost per episode was about $0.04 against $0.34. This is not a leaderboard result."

Why this wording works for an interviewer: it shows you can design a comparison, control one variable (the model), report intervals and say what the numbers do not show. The sources and the caveats are in `docs/benchmark-estimate.md`: the success rates are not statistically distinguishable (overlapping intervals), the cost figures are token-count estimates and not a bill, the 18 templates are among the simpler ones, one seed, one emulator image. If asked about the full benchmark, the honest answer is: "A full run costs roughly $9 to $15 for one pass on Sonnet by my estimate, and I have not decided to do it yet." (docs/real-run-decision.md)

The story of the first 0 of 20 pilot is a strength: it shows you check your own work. Tell it in one sentence: the harness was wrong, you found out why, and you republished.

## What NOT to claim

- Do not write "top", "best", "first", "state of the art", "outperforms" or "beats" about DroidPath. Only a measured comparison with the data attached may carry such a word, and none is in the repository today (the slot above is empty on purpose).
- Do not write a leaderboard position or an AndroidWorld percentage as if it were a benchmark score. The official table is archived and no valid full-suite run exists.
- Do not quote 50 of 54 without "18 of 116 templates, own harness, same model in both arms".
- Do not call the cost numbers measured bills; they are estimates from token counts.
- Do not say the test counts are coverage or that all tests pass unless you ran them that day.
- Do not claim iOS, local-model support or production use by others: none is in the repository.
- Do not claim the modeled figures (1 call and 39 tokens against 4.2 calls and 7,673 tokens) as measured; they are replay and cost-model numbers (docs/benchmarks.md, section 4).
- Do not claim Claude, Anthropic or any AI tool as co-author; say plainly what you decided and wrote. If asked about AI assistance in development, answer truthfully and specifically.
