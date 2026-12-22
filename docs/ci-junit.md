# Trace to JUnit XML in CI

`droidpath-mcp` can record every tool call of a session and export the record as JUnit XML. CI systems that read JUnit can then show each tool call as a test case.

This page covers the export only. Recording needs a session that talks to a device, so a trace comes from a run against a real or emulated Android device. `trace junit` does not run anything itself. No sample repository with a ready CI setup exists yet; the workflow below is a starting point that has not been run end to end.

## 1. Record a trace

Start the server with `--trace <dir>` (or set `DROIDPATH_TRACE_DIR`; `--trace` wins):

```bash
droidpath-mcp --trace ./traces
```

Each server run writes one `trace-<UTC time>-<id>.jsonl` file in that directory and prints its path to stderr. The file is created with mode `0600` on Unix. One line is written per tool call. Typed text is never recorded; other on-screen labels and tool results are saved after PII redaction. See "Trace & replay" in [guide.md](guide.md) for the full list of what a trace holds.

## 2. Export JUnit XML

```bash
droidpath-mcp trace junit ./traces/trace-<time>-<id>.jsonl --out report.xml
```

Without `--out` the XML is written next to the trace with an `.xml` extension. The command refuses to overwrite the trace file. The XML file is also created with mode `0600` on Unix.

## 3. What the XML contains

- One `testsuite` per trace, named after the trace file.
- One `testcase` per tool call, named after the tool, with its duration in seconds.
- `failure`: the tool call returned an error result.
- `skipped`: the result status is `requires_confirmation` or `secure_screen_active`. These are deliberate stops, not errors.
- The status is read from the `status` field of the JSON result.

Only the tool name, a status word and a fixed short message are written. Arguments, on-screen labels and result previews do not reach the XML.

## 4. GitHub Actions sketch

This job assumes a step earlier in the same job already ran your agent session with `--trace ./traces` against a device or emulator. That part depends on your setup and is not shown.

```yaml
      - name: Export trace as JUnit XML
        if: always()
        run: |
          trace=$(ls -t traces/trace-*.jsonl | head -n 1)
          droidpath-mcp trace junit "$trace" --out droidpath-junit.xml

      - name: Upload JUnit XML
        if: always()
        uses: actions/upload-artifact@v7
        with:
          name: droidpath-junit
          path: droidpath-junit.xml

      - name: Summarize test report
        if: always()
        run: |
          {
            echo "### DroidPath trace"
            grep -m 1 '<testsuite ' droidpath-junit.xml
          } >> "$GITHUB_STEP_SUMMARY"
```

The last step only prints the `testsuite` line (with its `tests`, `failures` and `skipped` attributes) into the job summary, so no extra action is needed. To get a per-test report in the pull request UI, feed `droidpath-junit.xml` to a JUnit reporting action of your choice; none is pinned here.

Traces can contain app names, messages and addresses. Upload the JSONL file as an artifact only after you have reviewed it.
