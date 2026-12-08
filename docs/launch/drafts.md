# Launch drafts (not published; review, then post yourself)

Rules for all posts: only use the verified numbers (0.32 ms vs 2,423.9 ms, one Pixel 10a, self-measured, versus `adb uiautomator dump`). Say Android only, MIT, single maintainer. Do not mention AndroidWorld until a real run exists. Reply to every comment in the first hours.

## Hacker News: Show HN

Title: Show HN: DroidPath – let AI agents read an Android UI tree instead of taking screenshots

Body (EN):
I built DroidPath because agents that control phones mostly loop on screenshot, guess, tap. DroidPath runs a small Kotlin daemon on the device that streams the accessibility tree, and a Rust MCP server that exposes nine tools, including one that routes to a known screen with A* over a persistent graph of screens it has seen.

On my Pixel 10a, reading the tree takes 0.32 ms versus 2,423.9 ms for an `adb uiautomator dump`. That is one device and one measurement setup; the scripts are in the repo so you can check it on yours.

It is MIT, Android only, and I am the only maintainer. There is a Python SDK, an Anthropic computer-use adapter, and a self-hosted relay. Payments, deletes and similar actions stop and ask for confirmation, and secure screens pause the agent.

What I would like to know: which phone tasks you would try first, and what breaks on your device.
Repo: https://github.com/V0val0x/DroidPath

## Reddit r/androiddev (EN)

Title: Open-source daemon that streams the accessibility tree to AI agents (Kotlin + Rust, MIT)

Short body: what it is, the one measured number with its caveat, link, and a direct question: "If you test automation with agents, what does your current setup cost you in time per step?" No marketing language, no cross-posting the same day.

## X / Threads (EN, 5 posts)

1. Agents that drive phones keep taking screenshots. DroidPath reads the UI tree instead. Open source, MIT.
2. On a Pixel 10a: 0.32 ms to read the tree vs 2,423.9 ms for `adb uiautomator dump`. One device, scripts in the repo.
3. One call to reach a screen: `android_navigate_to_node("Night Light", auto_explore=true)`. A* over a graph it learns as it goes.
4. Safety: payments, deletes and sends stop for confirmation; secure screens pause the agent.
5. `pip install droidpath` and the repo: github.com/V0val0x/DroidPath. Android only, one maintainer, issues welcome.

## MCP registry / directory listing text

DroidPath: Android control for AI agents through the on-device accessibility tree. Nine tools: navigate to a screen with A* routing, find and tap elements, read the UI tree, swipe, type, key events, device list, graph stats. MIT. Android only.

## Russian version (Habr / Telegram)

Заголовок: DroidPath: ИИ-агенты управляют Android через дерево доступности, а не скриншоты

Текст: коротко, что это, один измеренный результат с оговоркой (один Pixel 10a, сравнение с `adb uiautomator dump`), чем отличается от скриншотного подхода, что пока не умеет (только Android, один мейнтейнер, нет запуска на AndroidWorld), ссылка и вопрос читателям: какие сценарии на телефоне вы бы автоматизировали первыми.

## Sequence

Day 0 Show HN (weekday morning US Eastern) and answer all comments. Day 1 r/androiddev. Day 2 X thread and the 15 s reel. Week 2 Russian post. Do not post everything at once.
