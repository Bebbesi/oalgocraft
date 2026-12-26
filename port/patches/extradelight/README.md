# ExtraDelight (`extradelight`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/Lance5057/ExtraDelight` (base ref: `1.21`)
- **License:** `CC BY-NC-SA 4.0` (audit: `Non-commercial / No-derivatives (CC-BY-NC-SA-4.0)`) — **private LAN server use / patch-only documentation; do not redistribute modified jar/assets.**
- **Artifact (LAN bundle):** `extradelight-neoforge-26.4-26.4-2.7.2.jar` (10,819,117 B, `SHA-256: 2255466d3911b0255331ae487da05d4ac354e384ceca0b28fecdefc71774e6d5`)
- **Mod ID & Version:** `extradelight` `26.4-2.7.2`
- **Declared Dependencies:** `neoforge` (required `[26.4,)`), `minecraft` (required `[26.4,26.5)`), `farmersdelight` (required `[1.2,)`)
- **Static Verification (`oalgocraft-26.4-lan-bundle.zip`):**
  - `zipfile.ZipFile.testzip()`: `None` (PASS)
  - Bytecode scan: `473` classes, max class major `69` (Java 25 <= 69), `0` hits for `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/api/`.
  - Runtime in-game test: **Not tested in game** (static bytecode, manifest, and JSON validation only).
- **Bundle / Compatibility Notes:** Optional mod recipes guarded with `neoforge:mod_loaded` (`ERR=0`).
