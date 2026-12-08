# Good first issues (drafts to open as GitHub issues)

Label each `good first issue`. Keep each small, with a clear definition of done.

1. Add `android_launch_app(package)` tool. Done when: tool in schema, Rust handler, SDK method, one test, README row. (Closes the biggest gap versus mobile-mcp.)
2. Add `android_open_url(url)` tool. Same definition of done.
3. Add `android_long_press` tool. Same.
4. Add `android_get_screen_info` returning size and orientation.
5. `droidpath doctor` prints a clear message when adb is missing or the device is unauthorised, with the exact fix command.
6. Add a copy-paste MCP config snippet for Cursor and for Cline to the README, tested on a real client; fill `docs/compatibility.md`.
7. Add a "Troubleshooting" page: the five most common failures and fixes (collect them from real issues).
8. Record a 30 s terminal demo (asciinema or GIF) of the Night Light flow and add it to the README.
9. Test and document one non-Pixel device (Samsung or Xiaomi) in `docs/compatibility.md`.
10. Add the `needs_selection` flow as an example script in the Python SDK.
