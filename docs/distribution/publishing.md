# Publishing checklist (npm, MCP Registry)

Goal: `npx -y droidpath mcp --stdio` works, and the MCP Registry entry offers a one-line install.
Everything below needs the maintainer's accounts. Nothing here has been run.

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
4. In `server.json`, set the new `version` and add a `packages` block. The registry's documented shape is:
   ```json
   "packages": [
     {
       "registryType": "npm",
       "identifier": "droidpath",
       "version": "2.5.1",
       "transport": { "type": "stdio" }
     }
   ]
   ```
   DroidPath must be started as `mcp --stdio`, so the entry also needs those arguments. The registry page this was checked
   against does not show `packageArguments`; confirm that field against the current server schema before publishing.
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
