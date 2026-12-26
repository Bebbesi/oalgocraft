# Polytone (`polytone`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/MehVahdJukaar/polytone` (base ref: `26.3`)
- **License:** `Supplementaries Team License v.1.6` (audit: `Supplementaries Team License v1.2 (public redistribution prohibited)`) — **private LAN server use / patch-only documentation; do not redistribute modified jar/assets.**
- **Artifact (LAN bundle):** `polytone-26.4-6.9.1-neoforge.jar` (1,344,917 B, `SHA-256: e2a69c473fdbe319fa70a0a37e1848d81a841c1d27b4c164592525c29cdcf1f2`)
- **Mod ID & Version:** `polytone` `26.4-6.9.1`
- **Declared Dependencies:** `neoforge` (required `[26.4,)`), `minecraft` (required `[26.4,26.5)`), `sodium` (incompatible `[0,0.9)`), `nautilus_studio` (optional `[26.2-1.10.2,)`)
- **Static Verification (`oalgocraft-26.4-lan-bundle.zip`):**
  - `zipfile.ZipFile.testzip()`: `None` (PASS)
  - Bytecode scan: `558` classes, max class major `69` (Java 25 <= 69), `0` hits for `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/api/`.
  - Runtime in-game test: **Not tested in game** (static bytecode, manifest, and JSON validation only).
- **Bundle / Compatibility Notes:** Client-only (safe in `mods/`). LAN copy strips `META-INF/jarjar/` (`codecui`) to avoid colliding with `Supplementaries-Suite-26.4.jar`. Compatible with `sodium 0.9.4+mc26.4`.
