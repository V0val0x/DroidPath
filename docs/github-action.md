# GitHub Action: DroidPath Mobile Synthetic Flow

This repository ships a reusable composite GitHub Action in [`action.yml`](../action.yml) that runs deterministic Android synthetic/QA flows (`droidpath-mcp run-flow`), writes a PII-safe JUnit XML report, summarizes results in `$GITHUB_STEP_SUMMARY`, and optionally exports OpenTelemetry OTLP traces to Dynatrace, Jaeger, or any OTLP/HTTP collector.

## 1. Dry-Run Flow Validation (No Emulator Required)

Validate YAML/JSON flows and parameter bindings on every pull request:

```yaml
name: Validate Mobile Flows
on: [pull_request]

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: V0val0x/DroidPath@main
        with:
          flow: examples/flows/settings_smoke.yaml
          params: |
            settings_page=Battery
          dry-run: "true"
```

## 2. Live Emulator Synthetic Check with JUnit + Dynatrace OTLP

Run a synthetic check on an Android emulator (or self-hosted runner with a connected device), upload the JUnit report, and send OTLP traces to Dynatrace:

```yaml
name: Android Synthetic Monitoring
on:
  schedule:
    - cron: "*/30 * * * *"
  workflow_dispatch:

jobs:
  synthetic-smoke:
    runs-on: macos-15
    steps:
      - uses: actions/checkout@v7

      - name: Run DroidPath synthetic flow
        id: flow
        uses: V0val0x/DroidPath@main
        with:
          flow: examples/flows/settings_smoke.yaml
          params: |
            settings_page=Battery
          junit-path: droidpath-junit.xml
          otlp-endpoint: https://${{ vars.DYNATRACE_ENV_ID }}.live.dynatrace.com/api/v2/otlp
          otlp-headers: Authorization=Api-Token ${{ secrets.DYNATRACE_OTLP_TOKEN }}
          otlp-service-name: android-settings-synthetic

      - name: Upload JUnit report
        if: always()
        uses: actions/upload-artifact@v7
        with:
          name: droidpath-junit
          path: ${{ steps.flow.outputs.junit-path }}
```

## 3. Exit Codes

| Exit code | Meaning |
|---|---|
| `0` | All steps and assertions passed |
| `1` | One or more steps failed or an assertion did not match |
| `2` | Invalid flow file, missing required parameter, or invalid CLI/OTLP config |
| `3` | Deliberate safety stop (`requires_confirmation` or `secure_screen_active`) |

## 4. Security Notes

- All inputs in `action.yml` are passed through `env:` variables rather than inline shell interpolation.
- When `otlp-headers` is set, the action calls `::add-mask::` before running `droidpath-mcp` so API tokens do not appear in workflow logs.
- The JUnit XML report contains only step names, tool names, durations, and safe status words — never typed text, arguments, or raw screen labels.
