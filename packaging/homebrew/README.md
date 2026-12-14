# Homebrew formula for droidpath-mcp

This formula installs the native `droidpath-mcp` server from the GitHub
release assets. It does not install the Android daemon jar or the Node CLI.

## Install from a local checkout

There is no tap yet, so install the formula file directly:

```bash
brew install --formula ./packaging/homebrew/droidpath.rb
```

After editing the formula, reinstall with:

```bash
brew reinstall --formula ./packaging/homebrew/droidpath.rb
```

A tap can come later. Once a `homebrew-droidpath` tap exists, the commands will
be `brew tap V0val0x/droidpath` and `brew install droidpath`.

## Checksums

The formula carries the digests of the 2.6.0 release assets. For a later
release, change the version and the URLs, then:

1. Download the manifest of that release, for example:
   ```bash
   curl -fsSL https://github.com/V0val0x/DroidPath/releases/download/v2.6.0/checksums.txt
   ```
2. Find the line for the asset that matches your branch and replace that
   branch's digest.

| Platform | Asset name in `checksums.txt` |
|---|---|
| macOS Apple Silicon | `droidpath-mcp-aarch64-apple-darwin` |
| macOS Intel | `droidpath-mcp-x86_64-apple-darwin` |
| Linux ARM64 | `droidpath-mcp-aarch64-unknown-linux-gnu` |
| Linux x86_64 | `droidpath-mcp-x86_64-unknown-linux-gnu` |

Fill every branch, not only the one you use, so the formula is ready for other
machines. Keep the comments and the version in sync with the release tag.

## Other platforms

Homebrew does not run on Windows. Use `scripts/install.ps1` there. The release
also ships `droidpath-mcp-x86_64-pc-windows-msvc.exe` and
`droidpath-mcp-aarch64-pc-windows-msvc.exe` for that installer.
