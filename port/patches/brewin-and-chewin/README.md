# Brewin' And Chewin' (`brewinandchewin`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/Monad-Modding/BrewinAndChewin` (base ref: `1.21.1`)
- **License:** `MIT` (audit: `All Rights Reserved (LicenseRef-All-Rights-Reserved)`) — **private LAN server use / patch-only documentation; do not redistribute modified jar/assets.**
- **Artifact (LAN bundle):** `brewinandchewin-neoforge-26.4-26.4-4.5.0.jar` (1,217,768 B, `SHA-256: f081807013269dcfb71f7b92232d19466c22a80b02f6b24d75e8cab8159894d3`)
- **Mod ID & Version:** `brewinandchewin` `26.4-4.5.0`
- **Declared Dependencies:** `neoforge` (required `[26.4,)`), `minecraft` (required `[26.4,26.5)`), `farmersdelight` (required `[1.2,)`)
- **Static Verification (`oalgocraft-26.4-lan-bundle.zip`):**
  - `zipfile.ZipFile.testzip()`: `None` (PASS)
  - Bytecode scan: `191` classes, max class major `69` (Java 25 <= 69), `0` hits for `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/api/`.
  - Runtime in-game test: **Not tested in game** (static bytecode, manifest, and JSON validation only).
- **Bundle / Compatibility Notes:** Optional mod recipes guarded with `neoforge:mod_loaded` (`ERR=0`).
