# MCP catalogs, rankings and graders: what can DroidPath win?

Checked: 2026-12-23. Read-only web research; nothing was submitted, registered or posted.
Every number below has a source link. Items marked **[unverified]** could not be confirmed from a primary page.

## Short answer

- No catalog publishes a "top Android server" ranking with a readable number that a third party can check. The nearest verifiable things are (a) Glama's per-server quality score (TDQS) and letter grades, and (b) GitHub stars.
- By GitHub stars the Android/mobile leader is **mobile-next/mobile-mcp** with 11,541 stars. DroidPath has 16. Source: [GitHub API, checked 2026-12-23](https://api.github.com/repos/mobile-next/mobile-mcp) and [DroidPath](https://api.github.com/repos/V0val0x/DroidPath). Second by stars among Android-only servers: [CursorTouch/Android-MCP](https://github.com/CursorTouch/Android-MCP), 958.
- Being first by stars or usage is not realistic in the short term. A **tool-definition quality** lead is realistic and verifiable: Glama shows DroidPath at 4.4/5.0 on [its page](https://glama.ai/mcp/servers/V0val0x/DroidPath) against 3.4/5.0 for [mobile-mcp](https://glama.ai/mcp/servers/mobile-next/mobile-mcp) and 3.2/5.0 for [Android-MCP](https://glama.ai/mcp/servers/CursorTouch/Android-MCP). That is three servers, not a full comparison, and Glama has no Android category, so "top in category" cannot be claimed.
- The DroidPath Glama score is **stale**: it was computed on 2026-11-22 across 9 tools, and the repo now ships 15 (`schemas/mcp-tools.json`). The first improvement is getting Glama to rescore.

## 1. Glama

- Link: https://glama.ai/mcp/servers , our page https://glama.ai/mcp/servers/V0val0x/DroidPath
- What is ranked: per-server grades shown on each card. In the Android search the cards show License, Quality and Maintenance letter grades plus unlabeled numbers ([search results](https://glama.ai/mcp/servers?query=android)). The default sort there is "Search Relevance", not score.
- Our card: License A, Quality B, Maintenance without a grade on the card, unlabeled numbers 9 and 16 (same search, DroidPath entry). The server page shows TDQS 4.4/5.0, scored 2026-11-22, 9 tools; sub-scores Disambiguation 4/5, Naming Consistency 4/5, Tool Count 5/5, Completeness 4/5 ([page](https://glama.ai/mcp/servers/V0val0x/DroidPath)). The page shows no overall score and no security grade. So the card's "Quality B" and the page's 4.4 are two different displays; I could not find how Glama maps one to the other **[unverified]**.
- How the score is computed (open spec, [TDQS repo](https://github.com/glama-ai/tool-definition-quality-score)):
  - Per tool, six dimensions scored 1-5, weights: Purpose Clarity 25%, Usage Guidelines 20%, Behavioral Transparency 20%, Parameter Semantics 15%, Conciseness & Structure 10%, Contextual Completeness 10%.
  - Tiers: A >= 3.5, B >= 3.0 (passing), C >= 2.0, D >= 1.0, F < 1.0.
  - Server: overall = 0.7 x description quality + 0.3 x coherence. Description quality = round(0.6 x mean TDQS + 0.4 x minimum TDQS), computed only when at least 80% of tools are scored. Coherence = average of Disambiguation, Naming Consistency, Tool Count Appropriateness, Completeness (1-5 each). So one weak tool drags the whole server down.
  - The [Glama blog post](https://glama.ai/blog/2026-04-03-tool-definition-quality-score-tdqs) confirms the six dimensions but gives no weights; the repo is the source for the weights above.
  - Whether the score on a card is the 70/30 overall or only a component is not stated on the pages I read **[unverified]**.
- Listing: automatic from GitHub plus claim via `glama.json` (our file only has `maintainers`). Cost: none seen on the pages read **[unverified for paid tiers]**.
- Android category: none. The [category list](https://glama.ai/mcp/servers/categories) has 88 categories, none named mobile or Android; we are tagged App Automation, Autonomous Agents, OS Automation.
- Who leads, with a readable number: no leaderboard. Per-server TDQS: DroidPath 4.4 (9 tools, 2026-11-22), mobile-mcp 3.4 (37 tools, 2026-12-12), Android-MCP 3.2 (14 tools, 2026-11-23). Sources linked above.
- Third-party verifiable: yes, the formula is public and each page shows the date. The README badge `badges/score.svg` renders from Glama, so it is checkable by anyone.
- Chance: "highest TDQS among the well-known Android servers" is **likely achievable and already true in the three I checked**; "first in Android category" is not a thing Glama offers. Keep the claim as "TDQS 4.4/5.0 on Glama (scored 2026-11-22, 9 tools)" until rescored.

## 2. Official MCP Registry

- Link: https://registry.modelcontextprotocol.io , docs https://modelcontextprotocol.io/registry/about
- What it is: a metadata repository, "deliberately unopinionated"; ranking and ratings are left to downstream aggregators ([about](https://modelcontextprotocol.io/registry/about)). It does not rank servers.
- What the listing gives us (verified via the [API](https://registry.modelcontextprotocol.io/v0/servers?search=droidpath)): `io.github.V0val0x/droidpath`, versions 2.4.0, 2.5.0, 2.5.1, 2.5.2 and 2.6.0, all `active`, 2.6.0 is `isLatest`, published 2026-12-14. Namespace is verified through GitHub. Downstream sites (including PulseMCP, per the [PulseMCP submit page](https://www.pulsemcp.com/submit)) pull from it.
- Cost and rules: namespace authentication, character limits, manual takedown for spam ([about](https://modelcontextprotocol.io/registry/about)). No fee seen.
- Android category: none; search returns many unrelated "android" names (e.g. `ai.devicenexus/androidnexus`) in [this query](https://registry.modelcontextprotocol.io/v0/servers?search=android&limit=40). No metric to lead.
- Chance of "#1": not applicable. Value is distribution, not rank.
- Gap: `server.json` lists only the npm package (`droidpath` 2.6.0). Registry package types are listed in its [package-types guide](https://modelcontextprotocol.io/registry/package-types.md); whether a PyPI package entry would add reach was not verified **[unverified]**.

## 3. PulseMCP

- Link: https://www.pulsemcp.com/servers
- Metric shown: "Est Visitors (Week)", estimated weekly visitors to the listing page; method not stated. Default sort is "Recommended" ([Android search](https://www.pulsemcp.com/servers?q=android), 109 results).
- In the Android search: Scrcpy Android Control 1.7k and Phone Control (Android ADB) 1.2k are the highest Android-named entries on the first page; cross-platform entries Agent Device 1.9m and Mobile Device Control 76k are higher but are not Android-only.
- Listing: new submissions are paused; PulseMCP says to publish to the official registry and it will pick servers up later ([submit page](https://www.pulsemcp.com/submit)). Whether DroidPath is already listed there **[unverified]**: the Android search page did not show a DroidPath row on the first page.
- Third-party verifiable: the visitor estimate is a PulseMCP number only; it is not reproducible.
- Chance: low and not controllable (traffic-based).

## 4. Smithery

- Link: https://smithery.ai/servers
- The [servers page](https://smithery.ai/servers?q=android) shows 215 servers, no Android filter and no usage counts in the fetched text; it carries a banner that Smithery's MCP Proxy and managed identity shut down on October 31. The docs URL I tried returned 404, so listing rules and cost are **[unverified]**.
- Chance: nothing to win; low priority.

## 5. mcp.so

- Link: https://mcp.so , submit at https://mcp.so/submit
- Listing: submit a repo or server URL, review the fetched details, "listings go live after review" ([homepage](https://mcp.so/)). No fee stated. "Featured" is hand-picked; "Trending this week" appears sorted by stars (not stated explicitly).
- Android search returned one Android/iOS server, loupe, with an unlabeled metric of 26 ([search](https://mcp.so/servers?q=android)). No Android category seen.
- Chance: a listing is cheap; "#1" is not defined. Whether we are already listed **[unverified]**.

## 6. awesome-mcp-servers and similar lists

- Link: https://github.com/punkpeye/awesome-mcp-servers , 99,529 stars at check time ([GitHub API](https://api.github.com/repos/punkpeye/awesome-mcp-servers)).
- Rules ([CONTRIBUTING](https://raw.githubusercontent.com/punkpeye/awesome-mcp-servers/main/CONTRIBUTING.md)): PR editing `README.md`, alphabetical inside a category, public GitHub repo, and a **backlink to your Glama listing** (website or README badge) that is checked before merge. We already have the badge in README.
- Category: I searched the README headings; no Mobile or Android heading exists. mobile-next/mobile-mcp sits in a section whose heading I did not capture, and DroidPath is not in the file (grep on 2026-12-23). The nearest existing heading is "OS Automation".
- Metric: none; it is an editorial list, order is alphabetical. "Top" is not defined.
- Chance: getting listed is plausible; leading is not a concept here.

## 7. Security scanners and graders

- No independent security grader is wired into the catalogs above that I could confirm; Glama's DroidPath page shows no security grade ([page](https://glama.ai/mcp/servers/V0val0x/DroidPath)); the official registry delegates scanning to package registries and aggregators ([about](https://modelcontextprotocol.io/registry/about)).
- Third-party scanners exist, each self-published and unverified by me: RiskRubric MCP Scanner (Cloud Security Alliance research note, A-F across five domains, [spec](https://labs.cloudsecurityalliance.org/agentic/csa-research-note-riskrubric-mcp-scanner-spec-20260327/)), `owasp-mcp-scan` (A-F against the OWASP MCP Top 10, [npm](https://socket.dev/npm/package/owasp-mcp-scan)), mcp-trust (A-F catalog, [PyPI](https://socket.dev/pypi/package/mcp-trust)), loaditout.ai (letter grade on server pages). I did not run any of them. Using one on our own repo locally would be a read-only action; it still needs a decision before we cite a grade.
- Chance: a "security grade" claim is only possible after we run a scanner and publish the raw output; none exists today.

## 8. Who leads the Android/mobile space, by readable primary numbers

| Server | Stars (GitHub API, 2026-12-23) | Glama TDQS | Source |
|---|---|---|---|
| mobile-next/mobile-mcp | 11,541 | 3.4/5.0, 37 tools, 2026-12-12 | [repo](https://api.github.com/repos/mobile-next/mobile-mcp), [Glama](https://glama.ai/mcp/servers/mobile-next/mobile-mcp) |
| callstack/agent-device | 5,864 | not checked | [repo](https://api.github.com/repos/callstack/agent-device) |
| CursorTouch/Android-MCP | 958 | 3.2/5.0, 14 tools, 2026-11-23 | [repo](https://api.github.com/repos/CursorTouch/Android-MCP), [Glama](https://glama.ai/mcp/servers/CursorTouch/Android-MCP) |
| minhalvp/android-mcp-server | 824 | not checked | [repo](https://api.github.com/repos/minhalvp/android-mcp-server) |
| appium/appium-mcp | 528 | not checked | [repo](https://api.github.com/repos/appium/appium-mcp) |
| V0val0x/DroidPath | 16 | 4.4/5.0, 9 tools, 2026-11-22 | [repo](https://api.github.com/repos/V0val0x/DroidPath), [Glama](https://glama.ai/mcp/servers/V0val0x/DroidPath) |

Leader by stars: mobile-mcp (covers iOS and Android). Leader among Android-only by stars in this search: Android-MCP. The list is from `gh search repos "android mcp"` plus names I added by hand, so it is not exhaustive.

## 9. Honest chances

| Target | Realistic? | Why |
|---|---|---|
| #1 by stars in Android/mobile | No, near term | 16 vs 11,541 stars. Needs a distribution event, not a repo change. |
| #1 by usage on any catalog | No | No catalog shows a verifiable Android usage ranking. |
| Highest Glama TDQS among major Android servers | Likely (already true for 3 checked) | Public formula; needs rescore and a wider comparison before the claim is made. |
| Glama "A" quality grade | Plausible | Card shows Quality B now; an A tier needs score >= 3.5 on the formula, which the 4.4 TDQS already exceeds, so the card grade likely reflects something else or a stale/partial run **[unverified]**. |
| Third-party-verifiable security grade | Not yet | Nothing run, nothing published. |

## 10. Ordered checklist for our own repo

Each item lists what to change and why it should help under the public TDQS formula. None promises a score.

1. **Trigger a Glama rescore.** The page reflects 9 tools on 2026-11-22; the repo has 15 (`android_launch_app`, `android_wait_for`, `android_set_slider`, `android_long_press`, `android_open_url`, `android_get_screen_info` are new). Glama's own completeness note said "no app launch" and "no standalone wait" ([tools page](https://glama.ai/mcp/servers/V0val0x/DroidPath/tools)); both now exist. How to request a rescore is not documented on pages I read **[unverified]**; check the server page admin options (needs the maintainer's login).
2. **Fix `glama.json`.** It has only `maintainers`. Glama's schema at https://glama.ai/mcp/schemas/server.json lists what else it accepts; I did not read the schema fields **[unverified]**, so read it before editing.
3. **Rename for naming consistency.** Glama flagged `android_keyevent` and `android_graph_stats` as noun phrases against verb_noun. Renaming is a breaking change for users and docs (`CLAUDE.md`, recipes). Alternative with no break: keep names, add the verb in the annotation titles (already present). Decide before touching.
4. **Strengthen the weakest tool description first.** The formula weights the minimum tool at 40% of description quality. The shortest descriptions in `schemas/mcp-tools.json`: `android_long_press` (249 characters), `android_wait_for` (417), `android_list_devices` (435), `android_launch_app` (438). Add "when to use vs. `android_tap_element`", what is returned, and failure statuses, the way `android_graph_stats` already does.
5. **Disambiguate the three tap tools** (`android_tap_element`, `android_explore_and_click`, `android_navigate_to_node`): Glama's Disambiguation 4/5 note names exactly this overlap. Give each description one explicit "use X instead when ..." sentence, symmetrically.
6. **Add `outputSchema` to read tools.** No tool in `schemas/mcp-tools.json` has one (checked by script). The TDQS inputs include output schema per the [search summary of the spec](https://glama.ai/blog/2026-04-03-tool-definition-quality-score-tdqs) **[unverified weight]**.
7. **Add a top-level `title` field.** Titles currently live only inside `annotations`; the tools have no `title` key. Cheap and spec-valid; effect on score **[unverified]**.
8. **Tool-count note.** Glama gave Tool Count 5/5 at 9 tools and 3/5 at 37 tools for mobile-mcp. Going 9 to 15 may move it; do not add more tools to chase scores.
9. **README "Glama" section.** awesome-mcp-servers requires a backlink and Glama recommends a README section pointing to the listing ([CONTRIBUTING](https://raw.githubusercontent.com/punkpeye/awesome-mcp-servers/main/CONTRIBUTING.md)). The badge exists; add one sentence on browsing tools and quality scores. Do not print a score number in README until rescored, or label it with its date and tool count.
10. **`server.json` and `REGISTRY_LISTING.md` hygiene.** `REGISTRY_LISTING.md` still says v2.5.0 and fifteen tools in 2.5.2; update to 2.6.0 so catalogs that read it stay consistent. Registry entry is already `isLatest` at 2.6.0.
11. **Security evidence.** Keep `SECURITY.md` and the CodeQL workflow (`.github/workflows/codeql.yml`) visible in README; if we later run a scanner from section 7 on our own repo, publish the raw output with the command, and cite only that.
12. **Only then** submit to awesome-mcp-servers and mcp.so (user action, not done here) and re-run this research.

## 11. Claims we may make today, and ones we may not

- May: "TDQS 4.4/5.0 on Glama, scored 2026-11-22 across 9 tools" with the link. "Listed in the official MCP Registry, latest 2.6.0."
- May not: "#1", "top-rated", "best Android MCP", "highest quality", "A grade" or any security grade, until a dated third-party page shows it.
