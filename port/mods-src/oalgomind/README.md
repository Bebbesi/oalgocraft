# OalgoMind (MC 26.4 / NeoForge)

Client-side AI control bridge, live telemetry dashboard, CrashShield, and autonomous QA framework for **OalgoCraft MC 26.4** (`NeoForge 26.4.0.32-beta`, Temurin JDK 25).

OalgoMind lets contributors, testers, and AI agents inspect and drive a live Minecraft 26.4 client over loopback HTTP/JSON-RPC, SSE, and TCP NDJSON — without restarting the game between worlds or test suites.

## Features

- **185+ JSON-RPC 2.0 methods** (142 core + 43 companion/voice/debug) over loopback HTTP (`127.0.0.1:28765`, Bearer-authenticated) and TCP NDJSON (`127.0.0.1:28766`):
  - **Embodied AI Companions & Co-op:** summon persistent AI companions (`Antigravity`, `Kaira`, `Engineer`, `Sentinel`, `Builder`, `Scout`) with custom skins, FakePlayer world interaction, bilingual IT/EN chat orders, crafting, mining, schematic building, and point-of-view capture (`companion.*`).
  - **Optional Simple Voice Chat Integration:** soft-dependency voice plugin (`voicechat` 2.6+) supporting in-world companion speech playback, proximity/group listening, VAD silence endpointing, barge-in stop, and per-player privacy mute (bounded in-memory ring buffer, never auto-written to disk).
  - **Live Mod Diagnostics & Server Perf:** server-side block/entity/area inspection, OP/singleplayer smoke tests (`debug.test_block`, `debug.test_item`, `debug.test_recipe`, `debug.test_entity`), mod audits, rolling TPS/MSPT p95/max watchdog, and Log4j2 WARN/ERROR buffer (`debug.*`).
  - **World & Session Control:** zero-restart singleplayer world creation (`world.create_flat`), opening/disconnecting saves, multiplayer join, command execution with output capture.
  - **Perception & Vision:** live framebuffer PNG/JPEG capture (`vision.capture`, `vision.panorama`), 3D spatial block grid scanner, raycast + block-entity NBT/capability inspection, entity radar, hazard analyzer, audio/chat/toast listeners, UI screen/slot/widget introspector.
  - **Motor & Autonomy:** virtual keyboard/mouse input, aim controller, block placement/interaction/breaking, 3D A* pathfinder & navigator, safe miner, survival reflex engine, combat/weapon controller, crafting engine.
  - **Schematics & Factory Verification:** NBT / Sponge / Litematic parser, builder task, before/after machine state & energy/item/fluid/pressure/kinetic verification (`factory.snapshot`, `factory.verify`).
  - **Live Pack Knowledge:** live registry search (`knowledge.search`, `knowledge.mods`), recipe & usage index, FTB Quests & Age progression lookup, built-in modpack playbook.
  - **CrashShield & Log Diagnostics:** in-process screen/renderer guard mixins + ring-buffered log/error telemetry (`logs.recent`, `errors.recent`).
- **Built-in Web Console:** open `http://127.0.0.1:28765/console` in any browser for live viewport, vitals, logs, world switcher, and RPC runner.
- **Zero-Dependency Python Tooling (`tools/`):**
  - `tools/oalgomind_sdk.py` — typed stdlib-only Python client (`OalgoMindClient`).
  - `tools/oalgomind_cli.py` — command-line interface for manual inspection and scripting.
  - `tools/oalgomind_console.py` — live terminal companion console.
  - `tools/oalgomind_mcp_server.py` — Model Context Protocol (MCP) stdio server (95 tools) for Antigravity, Claude, Cursor, Codex, and other AI assistants.
  - `tools/oalgomind_voice_io.py` — stdlib-only WAV/PCM16 codec, linear resampler (`<= 2 MiB` cap), and pluggable TTS/STT backends.
  - `tools/oalgomind_companion_brain.py` — real-time Voice-to-AI-to-Voice & Chat co-op brain daemon subscribing to `/events` SSE.
  - `tools/oalgomind_agent.py` — autonomous goal-driven agent loop.
  - `tools/launch_oalgomind.py` — MC 26.4 launcher wrapper enforcing safe Temurin JDK 25 G1GC flags and waiting for `.oalgomind-session.json` + `/health`.
  - `tools/run_all_qa.py`, `tools/qa_autonomy_suite.py`, `tools/qa_factories_d1_d3.py`, `tools/qa_factories_d4_d8.py`, `tools/qa_factories_d9_d11.py`, `tools/qa_factories_d12_d14.py`, `tools/qa_jeg_verify.py`, `tools/qa_nontech_suite.py` — automated live QA suites covering autonomy, tech factory districts, firearms, and non-tech mods (magic, dimensions, bosses/mobs, combat/armor, vehicles, cooking/farming, decoration/utilities).

## Security Model

- Binds strictly to loopback (`127.0.0.1`), never exposed to the LAN.
- Generates a fresh per-session random 256-bit Bearer token written to `<gameDir>/.oalgomind-session.json`.
- Only `GET /health` (non-sensitive status) and static `/console` assets are unauthenticated; all `/rpc`, `/events`, `/state`, `/frame.*`, and TCP commands require the session token.
- Dedicated-server safe: all client classes are isolated behind `FMLEnvironment.getDist().isClient()`.

## Requirements

- **JDK 25** (Temurin `25.x` LTS; do **not** pass `-XX:+UseCompactObjectHeaders` or `-XX:+UseStringDeduplication`).
- **Python 3.11+** (stdlib only, no third-party `pip` packages required for `tools/`).
- An installed **OalgoCraft MC 26.4** client (`NeoForge 26.4.0.32-beta`).

## Building & Unit Tests

`gradle-wrapper.jar` is excluded from git by the repository-wide `*.jar` ignore rule (matching `.github/workflows/ci.yml`), so install **Gradle 8.14.3+** (or run `gradle wrapper --gradle-version 8.14.3` once to generate the wrapper jar locally).

From `port/mods-src/oalgomind/`:

```bash
# Run the 66 JUnit 5 tests and build build/libs/_oalgomind-1.0.0-mc26.4.jar
gradle test build --no-daemon
```

On Windows PowerShell / CMD (automatically uses `gradle-wrapper.jar`, `GRADLE_HOME`, or `gradle` on `PATH`):

```powershell
.\gw.cmd test build
```

Run the Python SDK, Console, and Launcher unit tests (no Minecraft instance required):

```bash
python tools/test_console_and_sdk.py
```

## Installing & Running

1. Copy `build/libs/_oalgomind-1.0.0-mc26.4.jar` into your OalgoCraft 26.4 client `mods/` folder.
2. Launch Minecraft 26.4 with OalgoMind enabled:

```bash
# Dry-run to inspect resolved JVM & game arguments
python tools/launch_oalgomind.py --client-root "<path-to-OalgoCraft/_client>" --dry-run

# Launch MC 26.4 and wait until OalgoMind /health is ready
python tools/launch_oalgomind.py --client-root "<path-to-OalgoCraft/_client>" --wait-title-screen
```

Or add the JVM properties manually to any launcher profile:

```text
-Doalgomind.enabled=true -Doalgomind.httpPort=28765 -Doalgomind.tcpPort=28766 -Doalgomind.crashShield=true
```

## Using OalgoMind

### Web Console

Read the session token from `<gameDir>/.oalgomind-session.json` and open:

```text
http://127.0.0.1:28765/console?token=<TOKEN>
```

### CLI & Companion Console

```bash
python tools/oalgomind_cli.py --game-dir "<gameDir>" health
python tools/oalgomind_cli.py --game-dir "<gameDir>" state
python tools/oalgomind_cli.py --game-dir "<gameDir>" rpc knowledge.stats
python tools/oalgomind_console.py --game-dir "<gameDir>"
```

### In-Game Co-op (Hub, Keybinds, `/mind` & Simple Voice Chat)

- **`H`** — Open the **Companion Hub** (summon/dismiss presets, cycle AI mode `Hybrid` / `External AI` / `Local Auto`, teleport/follow/stay/guard, toggle voice listening & mute, 1-click crosshair inspect & area lag audit).
- **`F9`** — Fallback Push-to-Talk (PTT) trigger for STT when not relying on continuous voice activity detection (`V` stays free for Simple Voice Chat, `J`/`K`/`F8` are untouched).
- **Commands (`/mind` or `/ai`):**
  - `/mind spawn kaira`, `/mind list`, `/mind tp Kaira`, `/mind follow Kaira`, `/mind stay Kaira`, `/mind guard Kaira`, `/mind dismiss Kaira`
  - `/mind order Kaira scava 8 ferro`, `/mind mode Kaira hybrid`, `/mind say Kaira Ciao!`
  - `/mind voice status`, `/mind voice listen on|off`, `/mind voice mute|unmute`, `/mind voice stop`
  - `/mind debug inspect|area|perf|test_block|test_item|test_recipe|test_entity|audit_mod`
- **Simple Voice Chat (optional soft dependency):** when installed, companions speak directly from their entity position with a dedicated `"AI Companions"` volume category. All heard audio stays strictly in a bounded 20-utterance in-memory buffer and can be muted per player at any time.

### Antigravity / MCP Setup (95 Tools)

Add OalgoMind to your MCP client config (Antigravity, Claude Desktop, Cursor, Codex):

```json
{
  "mcpServers": {
    "oalgomind": {
      "command": "python",
      "args": [
        "<path-to-oalgomind>/tools/oalgomind_mcp_server.py",
        "--game-dir",
        "<path-to-OalgoCraft/_client/game>"
      ]
    }
  }
}
```

Key companion voice & vision MCP tools:
- `mc_companion_speak` — single-call TTS synthesis (via `oalgomind_voice_io.py`) + upload to `companion.speak_audio` (with optional `chat: true`, `interrupt: true`, `lang: "it"|"en"`, `tts_backend: "auto"|"windows"|"openai"|"edge"|"piper"|"custom"`).
- `mc_companion_voice_recent` — lists recent heard utterances and optionally transcribes them (`transcribe: true`, `stt_backend`).
- `mc_companion_pov` — returns the companion's point-of-view frame as an MCP image content block.

### Real-Time Voice-to-AI-to-Voice Brain (`oalgomind_companion_brain.py`)

Run alongside Minecraft to connect `companion.chat`, `companion.alert`, `companion.voice_heard`, and `companion.voice_ptt` SSE events to an AI brain (secrets are read strictly from environment variables):

```bash
# Zero-API-key local Italian/English planner + offline Windows SAPI TTS
python tools/oalgomind_companion_brain.py --game-dir "<gameDir>" --provider local --tts windows --lang it --barge-in --auto-spawn

# OpenAI / Gemini OpenAI endpoint / Ollama / LM Studio / vLLM / local KAIRA
set OPENAI_API_KEY=your-key-in-env
python tools/oalgomind_companion_brain.py --game-dir "<gameDir>" --provider openai --model gpt-4o-mini --stt auto --tts windows --lang it --barge-in

# Local Ollama / KAIRA (no API key required on loopback)
python tools/oalgomind_companion_brain.py --game-dir "<gameDir>" --provider openai --base-url http://127.0.0.1:11434/v1 --model qwen2.5:14b --tts windows --lang en

# Player2 desktop compatibility (127.0.0.1:4315)
python tools/oalgomind_companion_brain.py --game-dir "<gameDir>" --provider player2 --stt player2 --tts windows --lang en
```

CLI shortcuts for companions and live debugging:

```bash
python tools/oalgomind_cli.py --game-dir "<gameDir>" companion spawn --preset kaira --name Kaira
python tools/oalgomind_cli.py --game-dir "<gameDir>" companion speak "Ciao! Ti seguo subito." --lang it --tts windows --chat
python tools/oalgomind_cli.py --game-dir "<gameDir>" debug perf
python tools/oalgomind_cli.py --game-dir "<gameDir>" debug area --radius 24
```

Verify voice IO and the brain daemon offline (zero network or mic required):

```bash
python tools/oalgomind_voice_io.py --self-test
python tools/oalgomind_companion_brain.py --self-test
```

### Automated QA Suites

```bash
# Run the full autonomy + tech factory suite in a single zero-restart MC session
python tools/run_all_qa.py --client-root "<path-to-OalgoCraft/_client>"

# Run the non-tech mod sweep (magic, dimensions, bosses/mobs, weapons/armor, vehicles, cooking, deco)
python tools/qa_nontech_suite.py --game-dir "<gameDir>" --out-dir qa_outputs/nontech
```

## Repository Layout

- `src/main/java/com/oalgocraft/mind/` — NeoForge 26.4 mod (`api`, `autonomy`, `bridge`, `core`, `guard`, `knowledge`, `motor`, `perception`, `schematic`).
- `src/main/resources/` — `META-INF/neoforge.mods.toml`, mixin config, built-in `knowledge/playbook.json`, and embedded `web/` console (`index.html`, `console.css`, `console.js`).
- `src/test/java/com/oalgocraft/mind/` — 66 JUnit 5 tests covering API contracts, HTTP/TCP bridge, perception, motor/autonomy, schematics/knowledge, and regression suites.
- `schematics/` — 79 `.nbt` factory schematics (`community/`, `part1/`, `part2/`) and JSON manifests.
- `tools/` — launcher, SDK, CLI, TUI console, MCP server, agent loop, and automated QA test suites.
