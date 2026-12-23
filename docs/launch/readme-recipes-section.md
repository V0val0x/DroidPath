# README section draft: verified recipes

Status: draft. Insert after `docs/recipes-benchmark.md` exists, then fill the slot from that file only and run `python3 scripts/check_claims.py README.md README_RU.md`. Do not insert before.

## English

### Verified recipes (prototype)

Let a model do a flow once. DroidPath records the tool calls in a trace and `droidpath.recipes` compiles it into a recipe: the state-changing steps plus postconditions (a label that must be present or absent on the final screen, or text that must appear). Repeats replay the steps with no model and check the result. If a step errors or a check fails, an optional fallback is called once, and every step is kept in an audit list.

```python
from droidpath import recipe_from_trace, run_recipe
from droidpath.recipes import label_present

recipe = recipe_from_trace("trace.jsonl", "battery", "Open Battery",
                           postconditions=[label_present("Battery")])
result = run_recipe(client, recipe, {}, fallback=my_agent)
print(result.success, result.used_fallback)
```

<!-- CLAIM-SLOT: recipes benchmark numbers go here -->

Safety: traces with a `requires_confirmation` or secure-screen stop, or with `confirmed`, are refused; replay stops on those statuses and never confirms for you; a recipe without a postcondition runs only with `allow_unverified=True`.

Limits: prototype, tested with fake clients and hand-written traces, not validated on a real device. It lowers the cost of repeats, not first-run success. Labels depend on language, device and app version, flaky UIs can fail a replay, and a check only catches the drift it describes. Python SDK only. Details: `docs/strategy.md` section 3, `packages/droidpath-sdk-python/README.md`.

## Русский

### Проверенные рецепты (прототип)

Модель проходит сценарий один раз. DroidPath записывает вызовы инструментов в трассу, а `droidpath.recipes` превращает её в рецепт: шаги, меняющие состояние, плюс постусловия (подпись, которая должна быть или не быть на финальном экране, или текст, который должен появиться). Повторы проигрывают шаги без модели и проверяют результат. Если шаг падает или проверка не проходит, один раз вызывается необязательный запасной вариант (fallback), а все шаги сохраняются в журнале аудита.

```python
from droidpath import recipe_from_trace, run_recipe
from droidpath.recipes import label_present

recipe = recipe_from_trace("trace.jsonl", "battery", "Open Battery",
                           postconditions=[label_present("Battery")])
result = run_recipe(client, recipe, {}, fallback=my_agent)
print(result.success, result.used_fallback)
```

<!-- CLAIM-SLOT: recipes benchmark numbers go here -->

Безопасность: трассы с остановкой `requires_confirmation` или защищённого экрана, а также с `confirmed`, отклоняются; проигрывание останавливается на этих статусах и никогда не подтверждает за вас; рецепт без постусловия запускается только с `allow_unverified=True`.

Ограничения: прототип, проверен на поддельных клиентах и написанных вручную трассах, на реальном устройстве не проверялся. Он снижает стоимость повторов, а не успех первого прохода. Подписи зависят от языка, устройства и версии приложения, нестабильный интерфейс может провалить проигрывание, а проверка ловит только тот дрейф, который в ней описан. Только Python SDK. Подробности: `docs/strategy.md`, раздел 3, `packages/droidpath-sdk-python/README.md`.
