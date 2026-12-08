# Migrating from mobile-mcp to DroidPath

Status: draft. The mobile-mcp column is from memory of its public tool list and must be checked against the version you run before this page is published. DroidPath column is from `schemas/anthropic-tools.json` (9 tools).

## Tool mapping

| Task | mobile-mcp (verify) | DroidPath | Gap |
|---|---|---|---|
| List devices | `mobile_list_available_devices` | `android_list_devices` | none |
| Read the screen | `mobile_list_elements_on_screen` | `android_get_ui_tree` | none, tree comes from the on-device daemon |
| Screenshot | `mobile_take_screenshot` | none by design | CLAUDE.md protocol forbids screenshots while the Shadow DOM stream is alive; add an opt-in tool if visual judgement is needed |
| Tap by coordinates | `mobile_click_on_screen_at_coordinates` | `android_tap_element` | check coordinate vs element semantics |
| Tap by label | n/a (agent picks from list) | `android_explore_and_click` | DroidPath advantage: scoring, auto-scroll |
| Go to a screen | n/a | `android_navigate_to_node` | DroidPath advantage: A* over the persistent graph |
| Swipe / scroll | `mobile_swipe_on_screen` | `android_swipe` | none |
| Type text | `mobile_type_keys` | `android_type_text` | none |
| Hardware keys | `mobile_press_button` | `android_keyevent` | none |
| Launch / stop / list apps | `mobile_launch_app`, `mobile_terminate_app`, `mobile_list_apps` | none | gap: add app lifecycle tools |
| Open URL | `mobile_open_url` | none | gap |
| Long press, double tap | `mobile_long_press_on_screen_at_coordinates`, `mobile_double_tap_on_screen` | none | gap |
| Orientation, screen size | `mobile_get_orientation`, `mobile_set_orientation`, `mobile_get_screen_size` | none | gap (screen size may be derivable from the tree) |
| iOS | supported | not supported | out of scope, Android only |

## What changes for your agent

1. Replace the screenshot-then-click loop with `android_navigate_to_node(target, auto_explore=true)` for known destinations and `android_explore_and_click(target)` for single elements.
2. Handle three new statuses: `needs_selection`, `requires_confirmation` (safety gate, never auto-confirm without the user), `secure_screen_active` (stop and ask the user to unlock).
3. Remove screenshot calls from the prompt; keep a fallback only for apps that block accessibility.

## Gaps to close before recommending a full switch

Each missing row above is a plan item. Until closed, state plainly that DroidPath has 9 tools and mobile-mcp has more, and that DroidPath is Android only.
