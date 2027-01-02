# LatexCraft Omega — Creative 3D MCP Pipelines Setup (`kay`)

All 3 creative MCP pipelines are installed, verified, and sandboxed to the isolated 3D studio directory:
`C:\Users\ludov\.gemini\antigravity\scratch\latexcraft_3d_studio`

Never modify `C:\CALLIE K SHADER\CALLIE SHADER K` (read-only) or the live `drake666` server.

---

## 1. Blender-Power-MCP 12 (`Q:\TOOL MCP AI`, Blender 5.2)

- **Binary:** `C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`
- **Python runtime:** `py -3.14` (all required packages including `fastmcp`, `pydantic-settings`, `cryptography`, `scipy`, `uvicorn`, `starlette`, `jsonschema` installed)
- **Isolated Daemons (Zero Collisions):**
  - **Callie (`DEFAULT`)**: `BLENDER_MCP_PORT=9879`
  - **Zae (`humanoid_slim`)**: `BLENDER_MCP_PORT=9880`
- **How to spawn / check isolated daemons:**
  Each port spawns its own detached headless Blender 5.2 process via `Win32_Process.Create` (survives shell exit) with a shared token in `%TEMP%\blender_mcp_session\mcp_token.txt`. Do **not** run `cleanup_blender_zombies.bat` while both workers are active, because it terminates all daemons.

```powershell
# Probe both isolated daemons (read-only)
py -3.14 tools\mcp_setup\blender_daemons.py --status

# Spawn/ensure isolated daemons on 9879 (Callie) and 9880 (Zae)
py -3.14 tools\mcp_setup\blender_daemons.py --ensure both

# Direct mcp_call.py invocation against Callie (9879)
$env:BLENDER_BIN = "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
$env:BLENDER_MCP_PORT = "9879"
py -3.14 "Q:\TOOL MCP AI\tests\mcp_call.py" get_scene_summary "{}"

# Direct mcp_call.py invocation against Zae (9880)
$env:BLENDER_BIN = "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
$env:BLENDER_MCP_PORT = "9880"
py -3.14 "Q:\TOOL MCP AI\tests\mcp_call.py" get_scene_summary "{}"

# Or via wrapper:
py -3.14 tools\mcp_setup\blender_daemons.py --call callie get_scene_summary "{}"
py -3.14 tools\mcp_setup\blender_daemons.py --call zae get_scene_summary "{}"
```

---

## 2. SubstancePainterMCP (`localhost:60041`)

- **Server:** `C:\Users\ludov\OneDrive\Desktop\SUB MCP\SubstancePainterMCP` (79 MCP tools, `.venv\Scripts\python.exe`)
- **Application:** `C:\Program Files\Adobe\Adobe Substance 3D Painter\Adobe Substance 3D Painter.exe` launched with `--enable-remote-scripting` via interactive scheduled task (detached from shell Job Object).
- **Approved Roots (pre-set automatically by `sp_call.py`):**
  - `SP_MCP_EXPORT_ROOTS` = `C:\Users\ludov\.gemini\antigravity\scratch\latexcraft_3d_studio`
  - `SP_MCP_PROJECT_ROOTS` = `C:\Users\ludov\.gemini\antigravity\scratch\latexcraft_3d_studio`
  - `SP_MCP_MESH_ROOTS` = `C:\Users\ludov\.gemini\antigravity\scratch\latexcraft_3d_studio`
  - `SP_MCP_BAKE_MESH_ROOTS` = `C:\Users\ludov\.gemini\antigravity\scratch\latexcraft_3d_studio`
  - `SP_MCP_RESOURCE_ROOTS` = `C:\Users\ludov\.gemini\antigravity\scratch\latexcraft_3d_studio`

```powershell
# Check status / relaunch detached if needed
py -3.14 tools\mcp_setup\sp_call.py --ensure-painter
py -3.14 tools\mcp_setup\sp_call.py painter_status "{}"
py -3.14 tools\mcp_setup\sp_call.py get_capabilities "{}"
py -3.14 tools\mcp_setup\sp_call.py --list-tools
py -3.14 tools\mcp_setup\sp_call.py --roots

# Call any of the 79 MCP tools with JSON string or @args.json
py -3.14 tools\mcp_setup\sp_call.py plan_project_creation "@args.json"
```

---

## 3. Blockbench MCP (`http://127.0.0.1:8787`)

- **Server:** `C:\Users\ludov\.gemini\antigravity\scratch\blockbench-mcp\dist\index.js` (86 MCP tools, 159/159 unit tests PASS)
- **Plugin:** `plugin\blockbench_mcp.js` synced to `%APPDATA%\Blockbench\plugins\blockbench_mcp.js` (permissions `net: true, fs: true` granted)
- **Application:** `C:\Users\ludov\AppData\Local\Programs\Blockbench\Blockbench.exe` (5.2.4, detached via interactive scheduled task)

```powershell
# Ping HTTP bridge or launch detached if stopped
py -3.14 tools\mcp_setup\bb_call.py ping
py -3.14 tools\mcp_setup\bb_call.py --ensure-blockbench
py -3.14 tools\mcp_setup\bb_call.py --list-tools

# Full MCP tool call (coached workflow, screenshots saved to %TEMP%\bb_preview_*.png)
py -3.14 tools\mcp_setup\bb_call.py get_status "{}"
py -3.14 tools\mcp_setup\bb_call.py list_formats "{}"

# Direct fast HTTP bridge command
py -3.14 tools\mcp_setup\bb_call.py --raw get_status "{}"
```

---

## 4. Isolated Staged Assets (`C:\Users\ludov\.gemini\antigravity\scratch\latexcraft_3d_studio`)

- **Callie (`DEFAULT`, port `9879`)**:
  - Bare body ref: `callie\ref\callie_base_ref.fbx` (read-only copy of `Callie NSFW.fbx`)
  - Full FBXCraft avatar ref: `callie\ref\Callie.fbx` + `callie\ref\Callie.json`
  - Existing 13 wearables: `callie\source\*.fbx`
  - Refined output dir: `callie\refined\`
- **Zae (`humanoid_slim`, port `9880`)**:
  - Bare Zae ref (PR #1407 exact base): `zae\ref\zae_bare_ref.blend` + `zae\ref\zae_anatomy_spec.json`
  - Full FBXCraft Zae avatar ref: `zae\ref\Zae.fbx` + `zae\ref\Zae.json`
  - Existing 13 `humanoid_slim` wearables: `zae\source\*.fbx`
  - Refined output dir: `zae\refined\`
  - **Note:** Do NOT use `zae\source\Azy_base.fbx` for Zae — `Azy` is an anthro dragon; use `zae\ref\zae_bare_ref.blend` / `zae\ref\Zae.fbx`!
- **Substance Painter (`port 60041`)**:
  - Working tree: `painter\{projects,exports,backups,previews,resources,staged}\{callie,zae}`
