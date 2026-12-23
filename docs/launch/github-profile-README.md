<!--
Draft for the repository V0val0x/V0val0x (GitHub shows it on the profile).
This is only a file. Nothing has been changed on the profile.
Fill in the lines marked TODO before publishing, or delete them.
-->

# Kirill

Student, building tools that let AI agents use real software safely. Looking for an internship.
<!-- TODO: university, year and country, if you want them on the page -->

## Main project: DroidPath

[**DroidPath**](https://github.com/V0val0x/DroidPath) is an open source (MIT) MCP server that lets an AI agent use an Android phone. The agent reads the accessibility tree, taps buttons by name, and stops before payments, sends and deletes.

- Rust core, Kotlin on-device service, Python SDK, Node.js CLI, 15 tools
- Safety gate (`requires_confirmation`), masked password fields, pause on secure screens
- Released as 2.6.0 on GitHub, PyPI, npm and the MCP Registry
- An evaluation harness for AndroidWorld, with the results and the faults of my own first attempt published in the repository: [benchmarks/androidworld](https://github.com/V0val0x/DroidPath/tree/main/benchmarks/androidworld)

A measured detail: a screen read took 37.68 ms on a Pixel 10a against 704.4 ms for an adb screenshot ([log and method](https://github.com/V0val0x/DroidPath/blob/main/docs/benchmarks.md)).

<!-- CLAIM-SLOT: token comparison result goes here -->

## Tools I use in this project

Rust, Kotlin, Python, Node.js, Android accessibility APIs and adb, the Model Context Protocol, GitHub Actions. The desktop app uses Tauri.

## Contact

<!-- TODO: add the email address you want recruiters to use -->
[LinkedIn](TODO) · [DroidPath on GitHub](https://github.com/V0val0x/DroidPath)
