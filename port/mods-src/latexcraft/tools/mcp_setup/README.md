# LatexCraft Omega — Creative 3D MCP Pipelines Setup

All 3 creative MCP pipelines are configured via environment variables (or a gitignored `tools/mcp_setup/.mcp_paths.local.json` file) and sandboxed to an isolated 3D studio directory (`LC_3D_STUDIO`).

Never modify read-only external shader/avatar reference projects or any live production Minecraft server.

---

## 1. Blender-Power-MCP 12 (`BLENDER_MCP_DIR`, Blender 5.2)

- **Binary:** `BLENDER_BIN` (default: `C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`)
- **MCP Bridge Dir:** `BLENDER_MCP_DIR`
- **Python runtime:** `py -3.14`
- **Isolated Daemons (Zero Collisions):**
  - **Callie (`DEFAULT`)**: `BLENDER_MCP_PORT=9879`
  - **Zae (`humanoid_slim`)**: `BLENDER_MCP_PORT=9880`
- **How to spawn / check isolated daemons:**
  Each port spawns its own detached headless Blender 5.2 process with a shared token in `%TEMP%\blender_mcp_session\mcp_token.txt`. Do **not** terminate all daemons while parallel workers are active.

```powershell
# Probe both isolated daemons (read-only)
py -3.14 tools\mcp_setup\blender_daemons.py --status

# Spawn/ensure isolated daemons on 9879 (Callie) and 9880 (Zae)
py -3.14 tools\mcp_setup\blender_daemons.py --ensure both

# Invoke via wrapper
py -3.14 tools\mcp_setup\blender_daemons.py --call callie get_scene_summary "{}"
py -3.14 tools\mcp_setup\blender_daemons.py --call zae get_scene_summary "{}"
```

---

## 2. SubstancePainterMCP (`localhost:60041`)

- **Server:** `SP_MCP_DIR` (`.venv\Scripts\python.exe`)
- **Application:** `SP_PAINTER_EXE` (default: `C:\Program Files\Adobe\Adobe Substance 3D Painter\Adobe Substance 3D Painter.exe`), launched with `--enable-remote-scripting`.
- **Approved Roots (pre-set automatically by `sp_call.py` from `LC_3D_STUDIO`):**
  - `SP_MCP_EXPORT_ROOTS`, `SP_MCP_PROJECT_ROOTS`, `SP_MCP_MESH_ROOTS`, `SP_MCP_BAKE_MESH_ROOTS`, `SP_MCP_RESOURCE_ROOTS`

```powershell
# Check status / relaunch detached if needed
py -3.14 tools\mcp_setup\sp_call.py --ensure-painter
py -3.14 tools\mcp_setup\sp_call.py painter_status "{}"
py -3.14 tools\mcp_setup\sp_call.py get_capabilities "{}"
py -3.14 tools\mcp_setup\sp_call.py --list-tools
py -3.14 tools\mcp_setup\sp_call.py --roots

# Call any MCP tool with JSON string or @args.json
py -3.14 tools\mcp_setup\sp_call.py plan_project_creation "@args.json"
```

---

## 3. Blockbench MCP (`http://127.0.0.1:8787`)

- **Server:** `BLOCKBENCH_MCP_DIR` (`dist\index.js`)
- **Plugin:** `plugin\blockbench_mcp.js` synced to `%APPDATA%\Blockbench\plugins\blockbench_mcp.js`
- **Application:** `%LOCALAPPDATA%\Programs\Blockbench\Blockbench.exe` (5.2.4+)

```powershell
# Ping HTTP bridge or launch detached if stopped
py -3.14 tools\mcp_setup\bb_call.py ping
py -3.14 tools\mcp_setup\bb_call.py --ensure-blockbench
py -3.14 tools\mcp_setup\bb_call.py --list-tools

# Full MCP tool call (screenshots saved to %TEMP%\bb_preview_*.png)
py -3.14 tools\mcp_setup\bb_call.py get_status "{}"
py -3.14 tools\mcp_setup\bb_call.py list_formats "{}"

# Direct fast HTTP bridge command
py -3.14 tools\mcp_setup\bb_call.py --raw get_status "{}"
```

---

## 4. Isolated Staged Studio Layout (`$LC_3D_STUDIO`)

- **Callie (`DEFAULT`, port `9879`)**:
  - Base body ref: `callie\ref\callie_base_ref.fbx`
  - Full FBXCraft avatar ref: `callie\ref\Callie.fbx` + `callie\ref\Callie.json`
  - Source 13 wearables: `callie\source\*.fbx` -> refined output: `callie\refined\`
- **Zae (`humanoid_slim`, port `9880`)**:
  - Base Zae ref: `zae\ref\zae_bare_ref.blend` + `zae\ref\zae_anatomy_spec.json`
  - Full FBXCraft Zae avatar ref: `zae\ref\Zae.fbx` + `zae\ref\Zae.json`
  - Source 13 `humanoid_slim` wearables: `zae\source\*.fbx` -> refined output: `zae\refined\`
- **Substance Painter (`port 60041`)**:
  - Working tree: `painter\{projects,exports,backups,previews,resources,staged}\{callie,zae}`
