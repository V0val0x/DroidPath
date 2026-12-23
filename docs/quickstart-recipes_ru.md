# Первый рецепт за пять минут

[English](quickstart-recipes.md) | **Русский**

Рецепт: это задача на телефоне, которую вы делаете один раз, а потом повторяете
одной командой. Ему не нужна модель ИИ, он сам проверяет результат и называет шаг,
на котором остановился. Здесь путь с нуля до рецепта, который проходит, рецепта,
который падает, и файла для pytest.

> Команды `quickstart`, `record` и `run-recipe` новее версии 2.6.0. До следующего
> релиза используйте во втором шаге [сборку из исходников](#из-исходников).

## 1. Что нужно

| | macOS | Linux (Debian, Ubuntu) | Windows |
|---|---|---|---|
| adb | `brew install --cask android-platform-tools` | `sudo apt install adb` | `winget install Google.PlatformTools` |
| Node.js 18+ | `brew install node` | [nodejs.org](https://nodejs.org) | `winget install OpenJS.NodeJS.LTS` |
| Python 3.9+ | `brew install python` | `sudo apt install python3 python3-venv` | `winget install Python.Python.3.12` |

JDK, Android Studio и root не нужны. После установки откройте новый терминал, чтобы
он увидел новые программы.

И одно устройство:

- **Эмулятор:** запустите его и дождитесь домашнего экрана. Для первой пробы лучше
  всего эмулятор, который не жалко.
- **Телефон (Android 8+):** Настройки > О телефоне, семь раз нажмите «Номер сборки».
  Затем Система > Для разработчиков > Отладка по USB. Подключите кабель и
  подтвердите запрос на телефоне.

## 2. Установка и проверка

Почти везде нужно виртуальное окружение: `pip` отказывается ставить пакеты в
системный Python.

macOS и Linux:

```bash
mkdir my-recipes && cd my-recipes
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install droidpath
npx -y droidpath quickstart
```

Windows PowerShell:

```powershell
mkdir my-recipes; cd my-recipes
py -3 -m venv .venv
.venv\Scripts\activate
python -m pip install droidpath
npx -y droidpath quickstart
```

`quickstart` проверяет adb, устройство, сервер и Python SDK. Если сервера нет, он
скачивает его и сверяет SHA-256, запускает помощника на устройстве и печатает
команды ниже уже с вашим устройством. Если чего-то не хватает, он пишет, что
набрать, и останавливается. Пакеты он не ставит и настройки устройства не меняет.
Если подключено несколько устройств, он попросит назвать одно.

В примерах ниже `python3` на Windows заменяйте на `python`. Добавляйте `--serial` и
`--daemon-port`, которые напечатал `quickstart`.

### Из исходников

Нужен [Rust](https://rustup.rs). В активном виртуальном окружении:

```bash
git clone https://github.com/V0val0x/DroidPath.git
cargo build --release -p droidpath-mcp --manifest-path DroidPath/Cargo.toml
python3 -m pip install -e DroidPath/packages/droidpath-sdk-python
node DroidPath/packages/droidpath-cli/bin/droidpath.mjs quickstart
```

## 3. Запись

```bash
python3 -m droidpath record battery.json --goal "Open the Battery page" \
  --do "launch com.android.settings" --do "tap Battery" --do "check Battery usage"
```

```text
  ok: launch com.android.settings
  ok: tap Battery
  ok: check Battery usage
wrote battery.json: 2 steps
  check label_present: Battery usage
  check package: com.android.settings
```

Пишите подписи так, как их показывает ваш телефон: на русском телефоне это,
например, `tap Батарея`. Если такой подписи нет, команда напечатает те, что есть, и
ничего не сохранит.

Уберите все `--do`, чтобы идти по шагам: после каждого шага видно, что можно нажать,
а ошибка в запись не попадает. Длинную задачу можно держать в текстовом файле, по
шагу на строку (`--steps task.txt`).

| Шаг | Что делает |
|---|---|
| `launch PACKAGE` | Открывает приложение на первой странице. Открытые страницы закрываются, несохранённый ввод в них теряется. При неверном имени показывает установленные приложения |
| `tap LABEL` | Нажимает элемент с этой подписью и прокручивает экран, чтобы его найти |
| `type NAME=TEXT` | Печатает в активное поле. `NAME` становится параметром, сам текст не сохраняется |
| `key NAME` | Нажимает клавишу, например `BACK`, `HOME` или `ENTER` |
| `wait LABEL` | Ждёт, пока подпись появится на экране |
| `open URL` | Открывает ссылку без `?` и `#` |
| `check LABEL` | Запуск успешен, только если эта подпись есть на последнем экране |

Без шага `check` проверки угадываются по последнему экрану. Прочитайте их: подпись
вроде «Заряжено» сегодня верна, а завтра нет.

## 4. Запуск

```bash
python3 -m droidpath run-recipe battery.json
```

```text
passed (verified), 2 tool calls
```

Код выхода 0: прошёл, 1: не прошёл, 3: решать должен человек. Если в рецепте есть
набранный текст, передайте значение: `-p NAME=TEXT`.

## 5. Как выглядит ошибка

Откройте `battery.json`, замените `Battery usage` на `Battery usagee` и запустите
снова:

```text
failed: postcondition failed: label_present 'Battery usagee'
hint: the app, its language or its layout may have changed since the recording; do the task again and compile a new recipe
```

Шаг, который перестал работать, называется так же, и следующие шаги не
отправляются.

## 6. В тесты

```bash
python3 -m droidpath export-test battery.json -o test_battery.py
python3 -m pip install pytest
python3 -m pytest test_battery.py
```

Задайте `ANDROID_SERIAL`, а также `DROIDPATH_DAEMON_PORT`, если `quickstart`
напечатал порт. Отчёты для CI: [JUnit](ci-junit.md).

## Чего рецепт не сделает

Шаг, который платит, отправляет или удаляет, и защищённый экран завершают запись с
кодом 3. Ничего не подтверждается и не сохраняется. Запуск рецепта останавливается
так же, и отключить это нельзя.

## Запись из своего скрипта на Python

Такой же след вызовов даёт и ваш код:

```python
from droidpath import DroidPathClient

with DroidPathClient(serial="emulator-5554", trace_dir="traces") as client:
    client.call_tool(
        "android_launch_app",
        {"package": "com.android.settings", "first_page": True, "include_screen": True},
    )
    client.call_tool("android_explore_and_click", {"target": "Battery", "include_screen": True})
```

```bash
python3 -m droidpath compile-recipe traces/<file>.jsonl -o battery.json \
  --name battery --goal "Open the Battery page" --check "label_present=Battery usage"
```

Подойдёт и сессия агента: запустите сервер с `--trace traces`. След скрывает
набранный текст, но хранит другие подписи с экрана, поэтому просмотрите его, прежде
чем кому-то отправлять.

## Если что-то не так

| Что видно | Что делать |
|---|---|
| `adb: No such file` или `ADB executable not found` | Установите adb (шаг 1) и откройте новый терминал |
| Устройство `unauthorized` | Разблокируйте телефон и подтвердите запрос отладки по USB |
| `several devices are attached` | Добавьте `--serial` и дайте каждому устройству свой `--daemon-port` |
| `Port ... is in use` | `quickstart` выбрал другой порт, используйте напечатанный |
| `droidpath-mcp binary not found` | Запустите `npx -y droidpath quickstart` или задайте `DROIDPATH_MCP_BIN` |
| `too old for recipes` | Обновите названную часть: в 2.6.0 рецептов нет |
| `externally-managed-environment` от pip | Используйте виртуальное окружение из шага 2 |
| `the screen could not be read` | Запустите помощника снова: `npx -y droidpath start` с тем же serial и портом |
| Linux: `no permissions` | `sudo apt install android-sdk-platform-tools-common` и переподключите телефон |

Подробнее о проверках, параметрах и ограничениях: [рецепты](../recipes/README.md) и
[измеренные повторы](recipes-benchmark.md).
