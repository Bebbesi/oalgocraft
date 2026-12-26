# Medieval Buildings (`medieval_buildings`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/Craft1x/MedievalBuildings` (base ref: `1.21`)
- **License:** `All Rights Reserved` (audit: `All Rights Reserved (LicenseRef-All-Rights-Reserved)`) — **private LAN server use / patch-only documentation; do not redistribute modified jar/assets.**
- **Artifact (LAN bundle):** `medieval_buildings-neoforge-26.4-26.4-1.1.0.jar` (200,502 B, `SHA-256: ce71fb5c57b93c1eb533fb8823306faaada8a6f65544dd0812f070b3e3d2ad50`)
- **Mod ID & Version:** `medieval_buildings` `26.4-1.1.0`
- **Declared Dependencies:** `neoforge` (required `[26.4,)`), `minecraft` (required `[26.4,26.5)`)
- **Static Verification (`oalgocraft-26.4-lan-bundle.zip`):**
  - `zipfile.ZipFile.testzip()`: `None` (PASS)
  - Bytecode scan: `1` classes, max class major `69` (Java 25 <= 69), `0` hits for `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/api/`.
  - Runtime in-game test: **Not tested in game** (static bytecode, manifest, and JSON validation only).
- **Bundle / Compatibility Notes:** Contains a residual `META-INF/mods.toml` template; NeoForge 26.4 loads `META-INF/neoforge.mods.toml`.
