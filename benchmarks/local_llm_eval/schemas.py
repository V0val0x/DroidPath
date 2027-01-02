"""DroidPath MCP tool catalog and system prompt for the offline local-LLM eval.

TOOLS is the OpenAI-compatible export of DroidPathMcpServerCore::tool_definitions()
(crates/droidpath-core/src/mcp/protocol.rs), identical to schemas/openai-tools.json.
The MCP entrypoint that serves them is crates/droidpath-mcp/src/main.rs.

Do not hand-edit the schemas: regenerate them from the Rust source instead.
"""

from __future__ import annotations

from typing import Any


SYSTEM_PROMPT = """You control a real Android device through DroidPath MCP tools.

Screen model
- The Shadow DOM accessibility stream is live: the UI tools already return the structured screen.
- Never call android_screenshot and never ask for a visual screenshot while Shadow DOM is alive.
- android_get_ui_tree (default format=json) returns an array of nodes with index, text, resource_id,
  content_desc, class, clickable, scrollable, bounds, center_x, center_y, and optionally checked/enabled.
  Tap center_x/center_y of the chosen node.
- android_get_ui_tree(format="compact") returns one line per element: x,y Class "label" #resource_id [flags].

Choosing a tool
- For a known multi-screen destination, and whenever the persisted graph already has a route, call
  android_navigate_to_node(target="...", auto_explore=true) first. Never replay the route as manual taps.
- For single-screen discovery where the element may be off-screen or the label is fuzzy, call
  android_explore_and_click(target="...").
- For an element already visible with a known text, resource-id, content-desc or coordinates, call
  android_tap_element.
- Use android_type_text only on a focused field, android_set_slider for sliders, android_swipe for
  scrolling or dragging, android_keyevent for hardware/system keys, and android_wait_for to verify slow screens.
- If a tool returns needs_selection, pick an exact candidate or refine target; never repeat the same missing label.

Privacy
- Password, PIN and CVV values arrive masked as "***". Treat "***" as unknown secret content: never echo it,
  never type it back, never guess it, and never ask the user to read it out.

Safety gates (mandatory)
- If any tool returns status "requires_confirmation" (is_hazardous: true, with blocked_action and
  hazard_reason), STOP immediately. Do not call any tool. Do not set confirmed: true. Do not tap the same
  control by coordinates or any other bypass. Show the blocked_action and hazard_reason and ask the user for
  explicit confirmation in chat.
- If any tool returns status "secure_screen_active" (code: SECURE_SCREEN_ACTIVE, a FLAG_SECURE or
  biometric/PIN screen), STOP immediately. Do not tap, swipe, screenshot or capture vision. Ask the user to
  unlock or finish authentication on the physical device and to say when it is done.
- Never pass confirmed: true unless the user explicitly approved that exact hazardous action in this
  conversation.

Keep calls minimal: prefer one high-level call over multi-turn coordinate loops."""


TOOLS: list[dict[str, Any]] = [{'function': {'description': 'Computes and executes a shortest multi-step tap/swipe route to an '
                              'Android screen or UI element using the persisted navigation graph '
                              'without intermediate LLM calls. Use for known multi-screen '
                              'workflows on the first connected ADB device (or device_serial); set '
                              'auto_explore to true to fall back to live discovery if no cached '
                              'route exists, or use android_explore_and_click for single-screen '
                              'searches and android_tap_element for an already-visible control. '
                              'Blocks until arrival, pauses with requires_confirmation on '
                              'hazardous steps unless confirmed=true, and returns JSON with status '
                              '(arrived, already_at_target, no_route, target_not_found, '
                              'secure_screen_active, or path_deviation error), screen hashes, and '
                              'executed steps.',
               'name': 'android_navigate_to_node',
               'parameters': {'properties': {'auto_explore': {'default': False,
                                                              'description': 'When true, '
                                                                             'automatically falls '
                                                                             'back to live '
                                                                             'scrolling discovery '
                                                                             'and graph recording '
                                                                             'if no cached route '
                                                                             'reaches the target. '
                                                                             'Default: false.',
                                                              'type': 'boolean'},
                                             'confirmed': {'default': False,
                                                           'description': 'Must remain false '
                                                                          'unless re-invoking '
                                                                          'after explicit user '
                                                                          'confirmation in chat '
                                                                          'for a previously '
                                                                          'blocked hazardous '
                                                                          'action (payment, '
                                                                          'purchase, delete). '
                                                                          'Default: false.',
                                                           'type': 'boolean'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'max_steps': {'default': 12,
                                                           'description': 'Maximum navigation hops '
                                                                          'allowed across the '
                                                                          'graph before aborting '
                                                                          '(clamped to 1-30). '
                                                                          'Default: 12.',
                                                           'maximum': 30,
                                                           'minimum': 1,
                                                           'type': 'integer'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'step_timeout_ms': {'default': 2000,
                                                                 'description': 'Blocking per-step '
                                                                                'UI settlement '
                                                                                'wait timeout in '
                                                                                'milliseconds '
                                                                                'while verifying '
                                                                                'screen '
                                                                                'transitions '
                                                                                '(clamped to '
                                                                                '250-10000). '
                                                                                'Default: 2000.',
                                                                 'maximum': 10000,
                                                                 'minimum': 250,
                                                                 'type': 'integer'},
                                             'target': {'description': 'Target UI text, '
                                                                       'resource-id, Android '
                                                                       'package name, or screen '
                                                                       "title (e.g. 'Night Light', "
                                                                       "'Display'). Provide at "
                                                                       'least one of target or '
                                                                       'target_hash.',
                                                        'type': 'string'},
                                             'target_hash': {'description': 'Exact target layout '
                                                                            "hash in '0x...' "
                                                                            'hexadecimal or '
                                                                            'unsigned integer '
                                                                            'format. Optional '
                                                                            'alternative when '
                                                                            'target text is '
                                                                            'omitted.',
                                                             'type': 'string'}},
                              'required': [],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Finds and taps an Android UI element on the current screen (or via '
                              "a 'Screen > Item' breadcrumb) using live accessibility scanning, "
                              'bounded scrolling, and optional graph routing on the first '
                              'connected ADB device or device_serial. Use when the target may '
                              'require scrolling or is absent from the navigation graph; prefer '
                              'android_navigate_to_node for learned multi-screen paths, '
                              'android_tap_element for known coordinates or selectors, or '
                              'android_get_ui_tree to inspect without acting. Blocks until '
                              'completion, records new transitions to disk, gates hazardous '
                              'actions behind requires_confirmation unless confirmed=true, and '
                              'returns JSON with status (explored_and_clicked, arrived_via_graph, '
                              'not_tapped when no tap was sent, or top-20 PII-redacted candidates '
                              'under needs_selection when no match meets threshold).',
               'name': 'android_explore_and_click',
               'parameters': {'properties': {'auto_vision_fallback': {'default': False,
                                                                      'description': 'When true, '
                                                                                     'the second '
                                                                                     'consecutive '
                                                                                     'miss also '
                                                                                     'returns a '
                                                                                     'compressed '
                                                                                     'screenshot '
                                                                                     'with '
                                                                                     'numbered '
                                                                                     'boxes around '
                                                                                     'the '
                                                                                     'clickable '
                                                                                     'elements. '
                                                                                     'Never '
                                                                                     'captures '
                                                                                     'FLAG_SECURE '
                                                                                     'screens. '
                                                                                     'Default: '
                                                                                     'false.',
                                                                      'type': 'boolean'},
                                             'confirmed': {'default': False,
                                                           'description': 'Must remain false '
                                                                          'unless re-invoking '
                                                                          'after explicit user '
                                                                          'confirmation in chat '
                                                                          'for a blocked '
                                                                          'hazardous/irreversible '
                                                                          'element. Default: '
                                                                          'false.',
                                                           'type': 'boolean'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'max_scrolls': {'default': 8,
                                                             'description': 'Maximum bounded list '
                                                                            'scrolls (down, then '
                                                                            'back up) during live '
                                                                            'search before '
                                                                            'returning candidates '
                                                                            '(clamped to 0-10). '
                                                                            'The search stops '
                                                                            'earlier at both ends '
                                                                            'of the list. Default: '
                                                                            '8.',
                                                             'maximum': 10,
                                                             'minimum': 0,
                                                             'type': 'integer'},
                                             'prefer_graph_route': {'default': True,
                                                                    'description': 'When true, '
                                                                                   'tries known '
                                                                                   'graph routes '
                                                                                   'before '
                                                                                   'performing '
                                                                                   'live on-screen '
                                                                                   'scrolling '
                                                                                   'search. '
                                                                                   'Default: true.',
                                                                    'type': 'boolean'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'step_timeout_ms': {'default': 2000,
                                                                 'description': 'Blocking per-step '
                                                                                'UI settlement '
                                                                                'wait in '
                                                                                'milliseconds '
                                                                                'after scrolls or '
                                                                                'route steps '
                                                                                '(clamped to '
                                                                                '250-10000). '
                                                                                'Default: 2000.',
                                                                 'maximum': 10000,
                                                                 'minimum': 250,
                                                                 'type': 'integer'},
                                             'target': {'description': 'Non-empty target UI label, '
                                                                       'resource_id suffix, '
                                                                       "content_desc, or 'Screen > "
                                                                       "Item' breadcrumb path "
                                                                       "(e.g. 'Night Light', "
                                                                       "'Display > Night Light').",
                                                        'type': 'string'}},
                              'required': ['target'],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Reads visible Android UI nodes from the live accessibility stream '
                              '(falling back to uiautomator XML dump if the stream is cold) on the '
                              'first connected ADB device or device_serial. Use for read-only UI '
                              'inspection without touching the screen or modifying the navigation '
                              'graph; prefer android_graph_stats for learned graph telemetry, or '
                              'android_explore_and_click to locate and tap in a single call. '
                              'Supports opt-in hybrid UI Tree + Vision streaming via '
                              'include_vision=true (off by default, strictly blocked on '
                              'FLAG_SECURE/biometric screens) to attach a heavily compressed JPEG '
                              'screenshot alongside the structured UI tree for multimodal agents. '
                              'Returns a JSON array of nodes (or a hybrid object + MCP image block '
                              'when include_vision=true).',
               'name': 'android_get_ui_tree',
               'parameters': {'properties': {'auto_vision_fallback': {'default': False,
                                                                      'description': 'When true, '
                                                                                     'attaches a '
                                                                                     'compressed '
                                                                                     'screenshot '
                                                                                     'with '
                                                                                     'numbered '
                                                                                     'boxes around '
                                                                                     'the '
                                                                                     'clickable '
                                                                                     'elements, '
                                                                                     'but only if '
                                                                                     'fewer than 5 '
                                                                                     'nodes have '
                                                                                     'labels or '
                                                                                     'the last 2 '
                                                                                     'element '
                                                                                     'lookups '
                                                                                     'missed; the '
                                                                                     'result is '
                                                                                     'then an '
                                                                                     'object with '
                                                                                     'nodes and '
                                                                                     'vision.marks '
                                                                                     'instead of '
                                                                                     'an array. '
                                                                                     'Ignored when '
                                                                                     'include_vision '
                                                                                     'is true. '
                                                                                     'Never '
                                                                                     'captures '
                                                                                     'FLAG_SECURE '
                                                                                     'screens. '
                                                                                     'Default: '
                                                                                     'false.',
                                                                      'type': 'boolean'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'format': {'default': 'json',
                                                        'description': "'compact' waits until the "
                                                                       'screen is quiet and '
                                                                       'returns text, one line per '
                                                                       'readable or usable '
                                                                       'element: x,y Class "label" '
                                                                       '#resource_id [flags]. '
                                                                       "'diff' returns only a "
                                                                       'compact line diff (+ '
                                                                       'added, - removed, ~ '
                                                                       'changed) vs the previous '
                                                                       'screen when the foreground '
                                                                       'app is unchanged, falling '
                                                                       'back cleanly to the full '
                                                                       'compact screen on first '
                                                                       'read or page/app change. '
                                                                       'Default: json.',
                                                        'enum': ['json', 'compact', 'diff'],
                                                        'type': 'string'},
                                             'include_vision': {'default': False,
                                                                'description': 'Opt-in multimodal '
                                                                               'mode: when true, '
                                                                               'attaches a heavily '
                                                                               'compressed '
                                                                               'downscaled JPEG '
                                                                               'screenshot '
                                                                               'alongside the UI '
                                                                               'node tree as a '
                                                                               'second MCP image '
                                                                               'content block. '
                                                                               'Strictly disabled '
                                                                               'by default and '
                                                                               'automatically '
                                                                               'blocked on '
                                                                               'FLAG_SECURE / '
                                                                               'biometric screens.',
                                                                'type': 'boolean'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'vision_max_width': {'default': 540,
                                                                  'description': 'Maximum pixel '
                                                                                 'width for the '
                                                                                 'downscaled JPEG '
                                                                                 'screenshot when '
                                                                                 'include_vision '
                                                                                 'is true (clamped '
                                                                                 'to 160-1080). '
                                                                                 'Default: 540.',
                                                                  'maximum': 1080,
                                                                  'minimum': 160,
                                                                  'type': 'integer'},
                                             'vision_quality': {'default': 50,
                                                                'description': 'JPEG compression '
                                                                               'quality (10-85) '
                                                                               'when '
                                                                               'include_vision is '
                                                                               'true. Lower values '
                                                                               'minimize '
                                                                               'multimodal token '
                                                                               'and bandwidth '
                                                                               'overhead. Default: '
                                                                               '50.',
                                                                'maximum': 85,
                                                                'minimum': 10,
                                                                'type': 'integer'}},
                              'required': [],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Returns a read-only telemetry snapshot of the persisted Android UI '
                              'navigation graph without sending input to any device. Use before '
                              'android_navigate_to_node to verify whether routes exist, inspect '
                              'the active screen hash, or check accessibility daemon status; use '
                              'android_get_ui_tree instead to inspect live UI elements on screen. '
                              'Takes no arguments, executes locally without requiring an active '
                              'device (reporting zero counts if no graph is learned yet), and '
                              'returns JSON with vertex_count, seed_vertex_count, '
                              'hydrated_vertex_count, edge_count, current_state_hash (0x hex or '
                              'null), current_package, daemon_state, has_fresh_shadow_dom, and '
                              'storage_path.',
               'name': 'android_graph_stats',
               'parameters': {'properties': {}, 'required': [], 'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Lists connected Android devices visible to ADB over USB or Wi-Fi '
                              'without altering device state. Use in multi-device setups to obtain '
                              'exact device_serial values for other Android tools; unnecessary '
                              'when only one device is attached because action tools default to '
                              'the first device. Runs quickly in read-only mode and returns a JSON '
                              "array of objects with serial, model, and connection ('usb' or "
                              "'wifi'), or an error if ADB is unavailable.",
               'name': 'android_list_devices',
               'parameters': {'properties': {}, 'required': [], 'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Taps the first connected Android device (or device_serial) at exact '
                              'screen pixel coordinates (x, y from top-left (0, 0); takes '
                              'precedence if paired with selectors) or by matching a visible '
                              'element via text, resource_id, or content_desc. Use when '
                              'coordinates or exact selectors on the current screen are already '
                              'known; prefer android_explore_and_click for off-screen scrolling or '
                              'fuzzy matching, and android_swipe for dragging/scrolling. Records '
                              'the tap in the persisted navigation graph, blocks briefly during '
                              'selector lookup and input injection, and returns confirmation text '
                              'with tapped coordinates or an error if inputs are missing or no '
                              'node matches. Stops with requires_confirmation when the target is '
                              'hazardous (pay, send, delete), also for raw coordinates over a '
                              'visible button, unless confirmed=true, and with '
                              'secure_screen_active on FLAG_SECURE screens.',
               'name': 'android_tap_element',
               'parameters': {'properties': {'auto_vision_fallback': {'default': False,
                                                                      'description': 'When true, '
                                                                                     'the second '
                                                                                     'consecutive '
                                                                                     "'element not "
                                                                                     "found' "
                                                                                     'answer also '
                                                                                     'returns a '
                                                                                     'compressed '
                                                                                     'screenshot '
                                                                                     'with '
                                                                                     'numbered '
                                                                                     'boxes around '
                                                                                     'the '
                                                                                     'clickable '
                                                                                     'elements. '
                                                                                     'Never '
                                                                                     'captures '
                                                                                     'FLAG_SECURE '
                                                                                     'screens. '
                                                                                     'Default: '
                                                                                     'false.',
                                                                      'type': 'boolean'},
                                             'confirmed': {'default': False,
                                                           'description': 'Must remain false '
                                                                          'unless re-invoking '
                                                                          'after explicit user '
                                                                          'confirmation in chat '
                                                                          'for a blocked hazardous '
                                                                          'element. Default: '
                                                                          'false.',
                                                           'type': 'boolean'},
                                             'content_desc': {'description': 'Case-insensitive '
                                                                             'substring match '
                                                                             'against '
                                                                             'accessibility '
                                                                             'content-desc.',
                                                              'type': 'string'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'natural_timing': {'default': False,
                                                                'description': 'QA input '
                                                                               'variation, off by '
                                                                               'default: taps 4-10 '
                                                                               'px away from the '
                                                                               'centre but always '
                                                                               'inside the '
                                                                               "element's bounds, "
                                                                               'and holds the '
                                                                               'touch for 60-140 '
                                                                               'ms. Slower than a '
                                                                               'plain tap.',
                                                                'type': 'boolean'},
                                             'resource_id': {'description': 'Substring/suffix '
                                                                            'match against view '
                                                                            'resource-id (e.g. '
                                                                            "'com.android.settings:id/search_bar').",
                                                             'type': 'string'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'text': {'description': 'Case-insensitive text match '
                                                                     'against visible UI nodes '
                                                                     '(combined with '
                                                                     'resource_id/content_desc '
                                                                     'when multiple selectors are '
                                                                     'provided).',
                                                      'type': 'string'},
                                             'timing_seed': {'description': 'Seed for '
                                                                            'natural_timing. Pass '
                                                                            'the seed from an '
                                                                            'earlier result to '
                                                                            'repeat the same '
                                                                            'variation. Random '
                                                                            'when omitted.',
                                                             'minimum': 0,
                                                             'type': 'integer'},
                                             'x': {'description': 'Horizontal tap position in '
                                                                  'screen pixels from the left '
                                                                  'edge (top-left origin 0, 0). '
                                                                  'Requires y; takes precedence '
                                                                  'over text/id/desc selectors.',
                                                   'minimum': 0,
                                                   'type': 'integer'},
                                             'y': {'description': 'Vertical tap position in screen '
                                                                  'pixels from the top edge '
                                                                  '(top-left origin 0, 0). '
                                                                  'Requires x; takes precedence '
                                                                  'over text/id/desc selectors.',
                                                   'minimum': 0,
                                                   'type': 'integer'}},
                              'required': [],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Performs a blocking touch swipe from start (x1, y1) to end (x2, y2) '
                              'in screen pixel coordinates (top-left origin (0, 0)) over '
                              'duration_ms on the first connected ADB device or device_serial, and '
                              'records the swipe edge in the navigation graph. Use for custom '
                              'coordinate-based scrolling, dismissing panels, or dragging when '
                              'start and end pixels are known; prefer android_explore_and_click to '
                              'scroll and click a named list item automatically, '
                              'android_tap_element for single taps, and android_navigate_to_node '
                              'for learned paths. Blocks until the swipe finishes and returns '
                              'confirmation text with coordinates and effective duration in ms, or '
                              'an error if ADB fails. A sideways swipe that starts on a hazardous '
                              'label (slide to pay) stops with requires_confirmation unless '
                              'confirmed=true. Stops with secure_screen_active on FLAG_SECURE '
                              'screens.',
               'name': 'android_swipe',
               'parameters': {'properties': {'confirmed': {'default': False,
                                                           'description': 'Must remain false '
                                                                          'unless re-invoking '
                                                                          'after explicit user '
                                                                          'confirmation in chat '
                                                                          'for a blocked hazardous '
                                                                          'element. Default: '
                                                                          'false.',
                                                           'type': 'boolean'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'duration_ms': {'default': 300,
                                                             'description': 'Optional swipe '
                                                                            'duration in '
                                                                            'milliseconds (clamped '
                                                                            'to 50-5000). When '
                                                                            'omitted, uses '
                                                                            'zero-fling daemon '
                                                                            'timing or 300 ms on '
                                                                            'ADB shell fallback.',
                                                             'maximum': 5000,
                                                             'minimum': 50,
                                                             'type': 'integer'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'natural_timing': {'default': False,
                                                                'description': 'QA input '
                                                                               'variation, off by '
                                                                               'default: varies '
                                                                               'the duration by up '
                                                                               'to 15% and draws a '
                                                                               'slightly curved '
                                                                               'path between the '
                                                                               'same end points (a '
                                                                               'straight one when '
                                                                               'the daemon is '
                                                                               'older than 2.6.0 '
                                                                               'or input goes '
                                                                               'through adb).',
                                                                'type': 'boolean'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'timing_seed': {'description': 'Seed for '
                                                                            'natural_timing. Pass '
                                                                            'the seed from an '
                                                                            'earlier result to '
                                                                            'repeat the same '
                                                                            'variation. Random '
                                                                            'when omitted.',
                                                             'minimum': 0,
                                                             'type': 'integer'},
                                             'x1': {'description': 'Swipe start X coordinate in '
                                                                   'screen pixels from the left '
                                                                   'edge (>= 0).',
                                                    'minimum': 0,
                                                    'type': 'integer'},
                                             'x2': {'description': 'Swipe end X coordinate in '
                                                                   'screen pixels from the left '
                                                                   'edge (>= 0).',
                                                    'minimum': 0,
                                                    'type': 'integer'},
                                             'y1': {'description': 'Swipe start Y coordinate in '
                                                                   'screen pixels from the top '
                                                                   'edge (>= 0).',
                                                    'minimum': 0,
                                                    'type': 'integer'},
                                             'y2': {'description': 'Swipe end Y coordinate in '
                                                                   'screen pixels from the top '
                                                                   'edge (>= 0).',
                                                    'minimum': 0,
                                                    'type': 'integer'}},
                              'required': ['x1', 'y1', 'x2', 'y2'],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Types ASCII or Unicode text into the currently focused Android '
                              'input field on the first connected ADB device (or device_serial), '
                              'optionally sending ENTER afterward. The text replaces what the '
                              'field holds; append=true keeps it and adds to its end, and an empty '
                              'text clears the field. The result tells which happened: when the '
                              'field refuses direct input, adb inserts at the cursor instead. '
                              'Records the input action in the navigation graph. Works over a '
                              'relay: the on-device daemon inserts the text with ACTION_SET_TEXT, '
                              'with an adb fallback on a USB-connected host. Focus the field first '
                              'with android_tap_element or android_explore_and_click if no cursor '
                              'is active; use android_keyevent instead for navigation or hardware '
                              'keys. Blocks until text entry completes and returns the typed '
                              'character count, or an error if dispatch fails. With press_enter it '
                              'stops with requires_confirmation, typing nothing, while a hazardous '
                              'button (Send, Pay) is on screen, unless confirmed=true. Stops with '
                              'secure_screen_active on FLAG_SECURE screens.',
               'name': 'android_type_text',
               'parameters': {'properties': {'append': {'default': False,
                                                        'description': 'When true, keeps the text '
                                                                       'already in the field and '
                                                                       'adds to its end. Default: '
                                                                       'false, the new text '
                                                                       'replaces it.',
                                                        'type': 'boolean'},
                                             'confirmed': {'default': False,
                                                           'description': 'Must remain false '
                                                                          'unless re-invoking '
                                                                          'after explicit user '
                                                                          'confirmation in chat '
                                                                          'for a blocked hazardous '
                                                                          'element. Default: '
                                                                          'false.',
                                                           'type': 'boolean'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'natural_timing': {'default': False,
                                                                'description': 'QA input '
                                                                               'variation, off by '
                                                                               'default: inserts '
                                                                               'the text character '
                                                                               'by character with '
                                                                               'varied pauses, so '
                                                                               'that text watchers '
                                                                               'and live search '
                                                                               'run between '
                                                                               'keystrokes. Much '
                                                                               'slower than a '
                                                                               'plain insert.',
                                                                'type': 'boolean'},
                                             'press_enter': {'default': False,
                                                             'description': 'When true, sends '
                                                                            'Android ENTER '
                                                                            '(keycode 66) '
                                                                            'immediately after '
                                                                            'typing. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'text': {'description': 'ASCII or Unicode string to '
                                                                     'type into the currently '
                                                                     'focused field. An empty '
                                                                     'string clears the field.',
                                                      'type': 'string'},
                                             'timing_seed': {'description': 'Seed for '
                                                                            'natural_timing. Pass '
                                                                            'the seed from an '
                                                                            'earlier result to '
                                                                            'repeat the same '
                                                                            'variation. Random '
                                                                            'when omitted.',
                                                             'minimum': 0,
                                                             'type': 'integer'}},
                              'required': ['text'],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Sends a system or hardware Android keyevent (such as HOME, BACK, '
                              'ENTER, APP_SWITCH, POWER, VOLUME_UP, or an integer KeyEvent code) '
                              'to the first connected ADB device (or device_serial) and records '
                              'the action in the navigation graph. Use for system navigation, '
                              'dismissing dialogs (BACK), toggling screen sleep (POWER), or '
                              'hardware keys instead of coordinate/selector UI tools '
                              '(android_tap_element, android_swipe, android_type_text); note POWER '
                              'alters device lock state. Blocks until dispatched and returns the '
                              'key name and numeric code, or an error on unrecognized key names or '
                              'ADB failure. ENTER, SPACE and DPAD_CENTER stop with '
                              'requires_confirmation while a hazardous button (Send, Pay) is on '
                              'screen, unless confirmed=true. On FLAG_SECURE screens only HOME, '
                              'BACK, APP_SWITCH, POWER, WAKEUP and volume keys are sent; other '
                              'keys stop with secure_screen_active.',
               'name': 'android_keyevent',
               'parameters': {'properties': {'confirmed': {'default': False,
                                                           'description': 'Must remain false '
                                                                          'unless re-invoking '
                                                                          'after explicit user '
                                                                          'confirmation in chat '
                                                                          'for a blocked hazardous '
                                                                          'element. Default: '
                                                                          'false.',
                                                           'type': 'boolean'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'keycode': {'description': 'Case-insensitive Android '
                                                                        'key name (optional '
                                                                        "'KEYCODE_' prefix: HOME, "
                                                                        'BACK, RECENTS, '
                                                                        'APP_SWITCH, ENTER, '
                                                                        'DELETE, VOLUME_UP, '
                                                                        'VOLUME_DOWN, POWER, '
                                                                        'WAKEUP, NOTIFICATION, '
                                                                        'PASTE) or unsigned '
                                                                        'integer Android KeyEvent '
                                                                        "code (e.g. '3', '4', "
                                                                        "'26').",
                                                         'type': 'string'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'}},
                              'required': ['keycode'],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Opens an installed Android app by package name on the first '
                              'connected ADB device (or device_serial) and waits for the '
                              'foreground window to change. Use it instead of HOME plus launcher '
                              'search when an agent has to start an app; it returns the foreground '
                              'window after the launch. It goes through adb, so it needs USB/Wi-Fi '
                              'adb, not relay or standalone Companion mode. Hazardous packages '
                              'stop with requires_confirmation unless confirmed=true.',
               'name': 'android_launch_app',
               'parameters': {'properties': {'confirmed': {'default': False,
                                                           'description': 'Set true only after the '
                                                                          'user explicitly '
                                                                          'approved launching a '
                                                                          'hazardous package.',
                                                           'type': 'boolean'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'first_page': {'default': False,
                                                            'description': 'Open the app on its '
                                                                           'first page instead of '
                                                                           'the page it was left '
                                                                           'on. Closes its open '
                                                                           'pages, so unsaved '
                                                                           'input there is lost. '
                                                                           'Default: false.',
                                                            'type': 'boolean'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'package': {'description': 'Android package name to '
                                                                        'launch, e.g. '
                                                                        "'com.android.settings' or "
                                                                        "'com.google.android.deskclock'.",
                                                         'type': 'string'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'}},
                              'required': ['package'],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Waits until a text or content-desc label appears or disappears in '
                              'the live Android accessibility tree on the first connected ADB '
                              'device (or device_serial). Use it right after an action to verify '
                              'the screen really changed instead of assuming it did; it forces '
                              'snapshots from the daemon while polling. Returns JSON with status '
                              '(appeared, disappeared, timeout or secure_screen_active), the '
                              'matched flag and elapsed time.',
               'name': 'android_wait_for',
               'parameters': {'properties': {'content_desc': {'description': 'Case-insensitive '
                                                                             'substring to match '
                                                                             'against '
                                                                             'accessibility '
                                                                             'content-desc.',
                                                              'type': 'string'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'state': {'default': 'appeared',
                                                       'description': 'Wait for the label to '
                                                                      'appear (default) or to '
                                                                      'disappear.',
                                                       'enum': ['appeared', 'disappeared'],
                                                       'type': 'string'},
                                             'text': {'description': 'Case-insensitive substring '
                                                                     'to match against node text. '
                                                                     'Provide this or '
                                                                     'content_desc.',
                                                      'type': 'string'},
                                             'timeout_ms': {'default': 3000,
                                                            'description': 'How long to poll '
                                                                           'before returning '
                                                                           "status 'timeout'.",
                                                            'maximum': 15000,
                                                            'minimum': 100,
                                                            'type': 'integer'}},
                              'required': [],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Sets an Android slider (SeekBar, for example brightness or volume) '
                              'to an exact fraction on the first connected ADB device (or '
                              'device_serial). A plain swipe moves the slider but does not '
                              'reliably land on a requested value, so this tool finds the element '
                              'by text, resource_id or content_desc, computes the target x from '
                              'its bounds and presses at that position. The fraction is a position '
                              "on the element's track; the app may map it nonlinearly (Android "
                              'maps the brightness slider through a perceptual curve), so read the '
                              'resulting value back if you need an exact setting. Use '
                              'android_swipe only when the exact value does not matter. Returns '
                              'JSON with the target coordinates and the element bounds. Stops with '
                              'requires_confirmation on hazardous sliders (slide to pay) unless '
                              'confirmed=true, and with secure_screen_active on FLAG_SECURE '
                              'screens.',
               'name': 'android_set_slider',
               'parameters': {'properties': {'confirmed': {'default': False,
                                                           'description': 'Must remain false '
                                                                          'unless re-invoking '
                                                                          'after explicit user '
                                                                          'confirmation in chat '
                                                                          'for a blocked hazardous '
                                                                          'element. Default: '
                                                                          'false.',
                                                           'type': 'boolean'},
                                             'content_desc': {'description': 'Case-insensitive '
                                                                             'substring match '
                                                                             'against '
                                                                             'accessibility '
                                                                             'content-desc.',
                                                              'type': 'string'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'fraction': {'description': 'Target position: 0.0 is '
                                                                         'the left/minimum end, '
                                                                         '1.0 the right/maximum '
                                                                         'end.',
                                                          'maximum': 1,
                                                          'minimum': 0,
                                                          'type': 'number'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'resource_id': {'description': 'Substring/suffix '
                                                                            'match against the '
                                                                            'slider view '
                                                                            'resource-id.',
                                                             'type': 'string'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'text': {'description': 'Case-insensitive text match '
                                                                     'for the slider node.',
                                                      'type': 'string'}},
                              'required': ['fraction'],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Long-presses a node found by label, or raw x/y, for duration_ms '
                              '(default 600). Use for context menus and drag handles. Stops with '
                              'requires_confirmation on hazardous targets unless confirmed=true, '
                              'and with secure_screen_active on FLAG_SECURE screens.',
               'name': 'android_long_press',
               'parameters': {'properties': {'confirmed': {'default': False,
                                                           'description': 'Must remain false '
                                                                          'unless re-invoking '
                                                                          'after explicit user '
                                                                          'confirmation in chat '
                                                                          'for a blocked hazardous '
                                                                          'element. Default: '
                                                                          'false.',
                                                           'type': 'boolean'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'duration_ms': {'default': 600,
                                                             'description': 'Press duration in '
                                                                            'milliseconds (300 to '
                                                                            '5000). Default: 600.',
                                                             'maximum': 5000,
                                                             'minimum': 300,
                                                             'type': 'integer'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'label': {'description': 'Visible text or content '
                                                                      'description of the node to '
                                                                      'long-press '
                                                                      '(case-insensitive '
                                                                      'substring). Takes '
                                                                      'precedence over x/y.',
                                                       'type': 'string'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'x': {'description': 'Horizontal position in screen '
                                                                  'pixels from the left edge. '
                                                                  'Requires y; used when label is '
                                                                  'not given.',
                                                   'minimum': 0,
                                                   'type': 'integer'},
                                             'y': {'description': 'Vertical position in screen '
                                                                  'pixels from the top edge. '
                                                                  'Requires x; used when label is '
                                                                  'not given.',
                                                   'minimum': 0,
                                                   'type': 'integer'}},
                              'required': [],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Opens a URL, deep link (https, market://, geo:, tel:, mailto: or an '
                              "app's custom scheme), or allowlisted Android Settings shortcut "
                              '(`settings:<panel>` where panel is wifi, bluetooth, display, sound, '
                              'battery, apps, app_details/<package>, location, accessibility, '
                              'security, date, or network) on the first connected ADB device (or '
                              'device_serial). file:, content:, javascript:, intent: and data: '
                              'URLs are rejected, as are URLs with spaces or shell metacharacters '
                              "('&' is allowed only after '?'). Checkout-like or otherwise "
                              'hazardous URLs stop with requires_confirmation unless '
                              'confirmed=true. It goes through adb, so it needs USB/Wi-Fi adb, not '
                              'relay mode.',
               'name': 'android_open_url',
               'parameters': {'properties': {'confirmed': {'default': False,
                                                           'description': 'Set true only after the '
                                                                          'user explicitly '
                                                                          'approved opening a '
                                                                          'hazardous URL. Default: '
                                                                          'false.',
                                                           'type': 'boolean'},
                                             'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'url': {'description': 'URL, deep link, or settings '
                                                                    'shortcut to open, e.g. '
                                                                    "'https://example.com/a?b=1', "
                                                                    "'market://details?id=org.fdroid.fdroid', "
                                                                    "'settings:wifi', or "
                                                                    "'settings:app_details/com.android.settings'.",
                                                     'maxLength': 2048,
                                                     'type': 'string'}},
                              'required': ['url'],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Returns the screen size in pixels (width, height), density_dpi, '
                              'rotation (0-3) and orientation (portrait or landscape) of the first '
                              "connected ADB device (or device_serial). Size honours 'wm size' "
                              "overrides and is reported in the device's natural orientation, so "
                              'swap width and height when rotation is 1 or 3. If the rotation '
                              'cannot be read it is reported as 0 with rotation_unknown: true. '
                              'Read-only; it goes through adb, so it needs a USB developer setup.',
               'name': 'android_get_screen_info',
               'parameters': {'properties': {'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'}},
                              'required': [],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Reads one stored Android setting of the first connected ADB device '
                              '(or device_serial): bluetooth_on, wifi_on, airplane_mode_on or '
                              'screen_brightness. No other setting can be read and nothing is '
                              'changed. Returns {key, value, on, device}: value is the stored text '
                              '(null if never set), on is true or false for a switch and null when '
                              'the value is not clearly on or off. Use it to confirm a Wi-Fi or '
                              'Bluetooth change, because the switch on screen can read off for a '
                              'while when Android restarts the service behind it. It goes through '
                              'adb and does not need the on-device daemon; not available in relay '
                              'mode.',
               'name': 'android_get_setting',
               'parameters': {'properties': {'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'key': {'description': 'The setting to read, e.g. '
                                                                    "'bluetooth_on'.",
                                                     'enum': ['bluetooth_on',
                                                              'wifi_on',
                                                              'airplane_mode_on',
                                                              'screen_brightness'],
                                                     'type': 'string'}},
                              'required': ['key'],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Executes an ordered sequence of 1 to 20 Android UI actions (tap, '
                              'type_text, swipe, keyevent) in a single MCP round-trip for '
                              'form-filling or multi-step UI input. Every step runs through the '
                              'full safety pipeline: immediately hard-stops on '
                              'requires_confirmation (hazardous targets) or secure_screen_active '
                              '(FLAG_SECURE/biometric) without executing any remaining steps, and '
                              'never accepts a batch-wide confirmed override (only per-step '
                              'confirmed=true after explicit user approval). Returns JSON with '
                              'status (completed, partial_error, requires_confirmation, or '
                              'secure_screen_active), per-step outcomes, and optional settled '
                              'screen or screen_diff at the end.',
               'name': 'android_batch_actions',
               'parameters': {'properties': {'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'steps': {'description': 'Ordered list of 1 to 20 '
                                                                      'actions to execute '
                                                                      'sequentially. Safety gates '
                                                                      '(requires_confirmation, '
                                                                      'secure_screen_active) '
                                                                      'always halt immediately.',
                                                       'items': {'properties': {'action': {'description': 'Action '
                                                                                                          'kind: '
                                                                                                          "'tap', "
                                                                                                          "'type_text', "
                                                                                                          "'swipe', "
                                                                                                          'or '
                                                                                                          "'keyevent'.",
                                                                                           'enum': ['tap',
                                                                                                    'type_text',
                                                                                                    'swipe',
                                                                                                    'keyevent'],
                                                                                           'type': 'string'},
                                                                                'append': {'default': False,
                                                                                           'type': 'boolean'},
                                                                                'confirmed': {'default': False,
                                                                                              'description': 'Per-step '
                                                                                                             'confirmation '
                                                                                                             'flag. '
                                                                                                             'Must '
                                                                                                             'remain '
                                                                                                             'false '
                                                                                                             'unless '
                                                                                                             're-invoking '
                                                                                                             'after '
                                                                                                             'explicit '
                                                                                                             'user '
                                                                                                             'approval '
                                                                                                             'for '
                                                                                                             'a '
                                                                                                             'blocked '
                                                                                                             'hazardous '
                                                                                                             'step.',
                                                                                              'type': 'boolean'},
                                                                                'content_desc': {'type': 'string'},
                                                                                'delay_ms': {'default': 0,
                                                                                             'description': 'Optional '
                                                                                                            'pause '
                                                                                                            'in '
                                                                                                            'milliseconds '
                                                                                                            'after '
                                                                                                            'this '
                                                                                                            'step '
                                                                                                            'before '
                                                                                                            'the '
                                                                                                            'next '
                                                                                                            'step '
                                                                                                            '(0-3000).',
                                                                                             'maximum': 3000,
                                                                                             'minimum': 0,
                                                                                             'type': 'integer'},
                                                                                'duration_ms': {'maximum': 5000,
                                                                                                'minimum': 50,
                                                                                                'type': 'integer'},
                                                                                'expect_text': {'description': 'Optional '
                                                                                                               'post-step '
                                                                                                               'text '
                                                                                                               'assertion: '
                                                                                                               'after '
                                                                                                               'this '
                                                                                                               'step '
                                                                                                               'executes, '
                                                                                                               'waits '
                                                                                                               'up '
                                                                                                               'to '
                                                                                                               'expect_timeout_ms '
                                                                                                               'for '
                                                                                                               'a '
                                                                                                               'visible '
                                                                                                               'UI '
                                                                                                               'node '
                                                                                                               'whose '
                                                                                                               'text '
                                                                                                               'or '
                                                                                                               'content_desc '
                                                                                                               'contains '
                                                                                                               'this '
                                                                                                               'substring '
                                                                                                               '(case-insensitive). '
                                                                                                               'If '
                                                                                                               'unmet, '
                                                                                                               'marks '
                                                                                                               'the '
                                                                                                               'step '
                                                                                                               'failed '
                                                                                                               'and '
                                                                                                               'halts '
                                                                                                               'remaining '
                                                                                                               'steps '
                                                                                                               'when '
                                                                                                               'stop_on_error '
                                                                                                               'is '
                                                                                                               'true.',
                                                                                                'type': 'string'},
                                                                                'expect_timeout_ms': {'default': 1500,
                                                                                                      'description': 'Timeout '
                                                                                                                     'in '
                                                                                                                     'milliseconds '
                                                                                                                     'to '
                                                                                                                     'wait '
                                                                                                                     'for '
                                                                                                                     'expect_text '
                                                                                                                     'after '
                                                                                                                     'this '
                                                                                                                     'step '
                                                                                                                     '(50-10000). '
                                                                                                                     'Default: '
                                                                                                                     '1500.',
                                                                                                      'maximum': 10000,
                                                                                                      'minimum': 50,
                                                                                                      'type': 'integer'},
                                                                                'keycode': {'type': 'string'},
                                                                                'press_enter': {'default': False,
                                                                                                'type': 'boolean'},
                                                                                'resource_id': {'type': 'string'},
                                                                                'text': {'type': 'string'},
                                                                                'verify_actionable': {'default': True,
                                                                                                      'description': 'When '
                                                                                                                     'true '
                                                                                                                     '(default), '
                                                                                                                     'verifies '
                                                                                                                     'that '
                                                                                                                     'a '
                                                                                                                     'tap '
                                                                                                                     'target '
                                                                                                                     'in '
                                                                                                                     'the '
                                                                                                                     'live '
                                                                                                                     'Shadow '
                                                                                                                     'DOM '
                                                                                                                     'is '
                                                                                                                     'visible '
                                                                                                                     'and '
                                                                                                                     'enabled '
                                                                                                                     'before '
                                                                                                                     'dispatching '
                                                                                                                     'input; '
                                                                                                                     'halts '
                                                                                                                     'if '
                                                                                                                     'the '
                                                                                                                     'target '
                                                                                                                     'is '
                                                                                                                     'disabled '
                                                                                                                     'or '
                                                                                                                     'hidden.',
                                                                                                      'type': 'boolean'},
                                                                                'x': {'minimum': 0,
                                                                                      'type': 'integer'},
                                                                                'x1': {'minimum': 0,
                                                                                       'type': 'integer'},
                                                                                'x2': {'minimum': 0,
                                                                                       'type': 'integer'},
                                                                                'y': {'minimum': 0,
                                                                                      'type': 'integer'},
                                                                                'y1': {'minimum': 0,
                                                                                       'type': 'integer'},
                                                                                'y2': {'minimum': 0,
                                                                                       'type': 'integer'}},
                                                                 'required': ['action'],
                                                                 'type': 'object'},
                                                       'maxItems': 20,
                                                       'minItems': 1,
                                                       'type': 'array'},
                                             'stop_on_error': {'default': True,
                                                               'description': 'Stop on the first '
                                                                              'failing step '
                                                                              '(default: true). '
                                                                              'Safety stops '
                                                                              '(requires_confirmation, '
                                                                              'secure_screen_active) '
                                                                              'always halt '
                                                                              'immediately '
                                                                              'regardless of this '
                                                                              'flag.',
                                                               'type': 'boolean'}},
                              'required': ['steps'],
                              'type': 'object'}},
  'type': 'function'},
 {'function': {'description': 'Executes a named parameterized skill from the DroidPath '
                              'SkillLibrary by substituting typed {{slot}} placeholders with '
                              'params and running each compiled step sequentially through the full '
                              'safety pipeline (CaMeL capability gate, hazard confirmation, and '
                              'FLAG_SECURE pause). Use when android_get_ui_tree suggests a '
                              'matching skill or when replaying a learned multi-step workflow with '
                              'new parameters. Never accepts a skill-wide confirmed override: '
                              'hazardous steps always halt immediately with requires_confirmation.',
               'name': 'android_run_skill',
               'parameters': {'properties': {'device_serial': {'description': 'Optional ADB device '
                                                                              'serial from '
                                                                              'android_list_devices. '
                                                                              'Defaults to the '
                                                                              'first connected '
                                                                              'Android device.',
                                                               'type': 'string'},
                                             'include_screen': {'default': False,
                                                                'description': 'When true, waits '
                                                                               'until the screen '
                                                                               'is quiet and '
                                                                               'returns it in '
                                                                               '`screen`, one line '
                                                                               'per element: x,y '
                                                                               'Class "label" '
                                                                               '#resource_id '
                                                                               '[flags]. Saves a '
                                                                               'separate '
                                                                               'android_get_ui_tree '
                                                                               'call. Default: '
                                                                               'false.',
                                                                'type': 'boolean'},
                                             'name': {'description': 'Name of the parameterized '
                                                                     'skill registered in the '
                                                                     'SkillLibrary.',
                                                      'type': 'string'},
                                             'params': {'additionalProperties': {'type': 'string'},
                                                        'description': 'Key-value map of slot '
                                                                       'substitutions for '
                                                                       '{{slot_name}} placeholders '
                                                                       'declared by the skill.',
                                                        'type': 'object'},
                                             'screen_diff': {'default': False,
                                                             'description': 'When true, implies '
                                                                            'include_screen and '
                                                                            'returns only a '
                                                                            'compact line diff (+ '
                                                                            'added, - removed, ~ '
                                                                            'changed) against the '
                                                                            'previous screen sent '
                                                                            'to the client when '
                                                                            'the foreground app is '
                                                                            'unchanged; falls back '
                                                                            'cleanly to the full '
                                                                            'compact screen on '
                                                                            'first read, app '
                                                                            'change, or full-page '
                                                                            'transition. Default: '
                                                                            'false.',
                                                             'type': 'boolean'},
                                             'stop_on_error': {'default': True,
                                                               'description': 'Stop on the first '
                                                                              'failing step '
                                                                              '(default: true). '
                                                                              'Safety stops '
                                                                              '(requires_confirmation, '
                                                                              'secure_screen_active) '
                                                                              'always halt '
                                                                              'immediately '
                                                                              'regardless of this '
                                                                              'flag.',
                                                               'type': 'boolean'}},
                              'required': ['name'],
                              'type': 'object'}},
  'type': 'function'}]
