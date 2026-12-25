# 30-Second Demo: 100% Local Private Android Agent

Format: terminal + phone mirror side by side, captions burned in, optional VO. No cloud dashboards and no API-key screens ever appear. Do not fake latency; the `37.68 ms` badge is a labeled benchmark number, not a timer for the whole navigation.

## 0:00-0:05 - Local-only setup

**Visual:** Split screen. Left: terminal. Right: Pixel on a desk with Settings open. A stamp lands: `0 CLOUD API KEYS`.

**Terminal:**
```bash
$ curl -s http://127.0.0.1:8000/v1/models    # local model answers
$ adb devices                               # Pixel 10a   device
$ env | grep -Ei 'OPENAI|ANTHROPIC|GOOGLE' || echo "no cloud API keys"
no cloud API keys
```

**Caption:** Model on 127.0.0.1. Phone on ADB. Zero cloud keys.

**VO (optional):** "Everything in this demo runs on localhost."

## 0:05-0:15 - One-call navigation

**Visual:** Agent chat. One tool card expands: `android_navigate_to_node`. The phone moves Display > Night Light and lands on the toggle. Green badge: `arrived · 1 step`. Second badge: `37.68 ms tree read` (benchmark label).

**Agent/terminal:**
```text
> Open Night Light settings

android_navigate_to_node(target: "Night Light", auto_explore: true)
<- {"status": "arrived", ...}    # cached A* route: 1 step
```

**Caption:** Cached route in `shadow_graph.json` -> 1 call. 37.68 ms screen read.

**VO:** "The route is already in the graph, so one call walks the whole path."

## 0:15-0:25 - Hazardous action: stop

**Visual:** User asks to clear app data. The tool card flips amber: `requires_confirmation`. A red `STOP` badge covers the phone's Delete button; there is no tap ripple. The agent message appears: "This deletes data. Approve?"

**Agent/terminal:**
```text
> Clear all app data

android_explore_and_click(target: "Delete")
<- {"status": "requires_confirmation", "is_hazardous": true,
    "blocked_action": "...", "hazard_reason": "..."}

Agent: This is destructive. Should I proceed?    # no click sent
```

**Caption:** Hazardous? The agent stops. It never sends `confirmed: true` on its own.

**VO:** "DroidPath gates destructive actions. The agent stops and asks; it never clicks through."

## 0:25-0:30 - End card

**Visual:** Dark card.

```text
100% LOCAL ANDROID AGENT

1  ollama serve          # or strata-engine :8000
2  droidpath-mcp doctor
3  hermes chat

No cloud APIs. No screenshots. No API keys.
Trees stay on localhost. Passwords are ***. FLAG_SECURE pauses input.

github.com/V0val0x/DroidPath -> examples/local-private-agent
```

**Caption:** 3 commands. 0 cloud calls.

**VO:** "Three commands, no cloud, and the phone stays private."

## Production Notes

- Show the benchmark badge only as `37.68 ms screen read (Pixel 10a)`; do not imply the full navigation took 37.68 ms.
- Blur notifications and any personal data; use a test device.
- Keep the cursor and phone mirror in real time; cut loading waits, do not speed them up.
