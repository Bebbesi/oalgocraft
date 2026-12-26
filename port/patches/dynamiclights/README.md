# Dynamic Lights (`dynamiclights`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/Tschipcraft/dynamiclights` (base ref: `master`)
- **License:** `Custom` (audit: `Tschipcraft Custom License v1.0 (re-upload/redistribution prohibited)`) — **private LAN server use / patch-only documentation; do not redistribute modified jar/assets.**
- **Artifact (LAN bundle):** `dynamiclights-neoforge-26.4-26.4-1.9.3.jar` (305,065 B, `SHA-256: 806d209e7bc14ee48701327f6901fdf7b7b812a8e808d308339975ab54b062a7`)
- **Mod ID & Version:** `dynamiclights` `1.9.3+mod`
- **Declared Dependencies:** `neoforge` (required `[26.4,)`), `minecraft` (required `[26.4,26.5)`), `midnightlib` (optional `[1.0.0,)`)
- **Static Verification (`oalgocraft-26.4-lan-bundle.zip`):**
  - `zipfile.ZipFile.testzip()`: `None` (PASS)
  - Bytecode scan: `1` classes, max class major `69` (Java 25 <= 69), `0` hits for `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/api/`.
  - Runtime in-game test: **Not tested in game** (static bytecode, manifest, and JSON validation only).
- **Bundle / Compatibility Notes:** Note: `check_json_26_4.py` reports 257 pre-existing 1.20.x plural data/tag folder warnings (`ERR=257`).
