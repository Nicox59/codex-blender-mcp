If the user asks to install, register, or set up this Blender MCP on Windows, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-codex-blender-mcp.ps1
```

What the installer does:

- runs `npm install`
- runs `npm run build`
- copies this repo into `~/plugins/codex-blender-mcp`
- updates `~/.agents/plugins/marketplace.json` with a personal marketplace entry

After the script finishes:

- tell the user to restart Codex or reopen the plugin picker if needed
- if Blender is not in `PATH`, tell the user to set `BLENDER_PATH`
- if the user only wants to refresh the marketplace entry, pass `-SkipNpmInstall -SkipBuild`
