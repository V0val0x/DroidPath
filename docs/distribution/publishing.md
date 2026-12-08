# Publishing checklist (npm, MCP Registry)

Goal: `npx -y droidpath mcp --stdio` works, and the MCP Registry entry offers a one-line install.
Everything below needs the maintainer's accounts. Nothing here has been run.

Version bump note: the version also lives in `Cargo.toml` (and the matching `Cargo.lock` entries), `android-daemon/build.gradle.kts`,
`packages/droidpath-sdk-python/pyproject.toml`, `apps/droidpath-desktop/package.json`. The CLI refuses a bundled daemon jar that does not
contain the binary's version, so rebuild and sync the jar (`android-daemon/scripts/build-dex.sh`, `node packages/droidpath-cli/scripts/sync-daemon.mjs`) after the bump.

## State when this was written

- npm: the name `droidpath` returned 404 (not registered) on 2026-12-08, so it is free to claim.
- The CLI already has a `mcp` command that finds or downloads `droidpath-mcp` (SHA-256 verified against `checksums.txt`)
  and passes stdio straight through; a test covers that stdout is untouched.
- `packages/droidpath-cli/package.json` now carries `mcpName: io.github.V0val0x/droidpath`, which must equal the `name` in `server.json`
  (a test checks this).
- The registry already has `io.github.V0val0x/droidpath@2.5.0` without `packages`. A version cannot be published twice,
  so adding the npm package needs a new version.

## Steps

1. Pick the release version (for example 2.5.1) and bump it everywhere the project keeps it:
   `Cargo.toml`, `packages/droidpath-cli/package.json`, `server.json`, and the SDK if it follows the same number.
2. Tag and let the release workflow build binaries and `checksums.txt`. The CLI downloads from that release.
3. Publish the npm package (maintainer login, 2FA):
   ```
   cd packages/droidpath-cli
   npm publish --access public
   ```
4. In `server.json`, set the new `version` and add a `packages` block. Shape checked against the registry's server schema
   (`runtimeHint`, `transport`, and `packageArguments` with a positional `value` are all defined there):
   ```json
   "packages": [
     {
       "registryType": "npm",
       "identifier": "droidpath",
       "version": "2.5.1",
       "runtimeHint": "npx",
       "transport": { "type": "stdio" },
       "packageArguments": [
         { "type": "positional", "value": "mcp" }
       ]
     }
   ]
   ```
   `droidpath mcp` already defaults to stdio. The `version` here must be an exact npm version that is already published
   (ranges and `latest` are rejected) and that contains `mcpName`.
5. Publish to the registry:
   ```
   mcp-publisher validate
   mcp-publisher login github
   mcp-publisher publish
   ```
6. Check the entry at `https://registry.modelcontextprotocol.io/v0/servers?search=io.github.V0val0x/droidpath`.
   Directories such as mcprush refresh on their own schedule.

## Optional follow-up

Automate steps 3 and 5 in the release workflow (npm token as a secret, registry login via GitHub OIDC) once a manual run has worked once.
