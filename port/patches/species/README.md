# Species (`species`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/Peculiar-Room/Species` (base ref: `main`)
- **License:** `All Rights Reserved` (audit: `All Rights Reserved (LicenseRef-All-Rights-Reserved)`) — **private LAN server use / patch-only documentation; do not redistribute modified jar/assets.**
- **Artifact (LAN bundle):** `species-neoforge-26.4-26.4-3.5.jar` (41,588,624 B, `SHA-256: 455c1b4ca463fcd4063738fdbff157bdd285f8353b4d01f39aaf4633e611a435`)
- **Mod ID & Version:** `species` `26.4-3.5`
- **Declared Dependencies:** `neoforge` (required `[26.4,)`), `minecraft` (required `[26.4,26.5)`)
- **Static Verification (`oalgocraft-26.4-lan-bundle.zip`):**
  - `zipfile.ZipFile.testzip()`: `None` (PASS)
  - Bytecode scan: `251` classes, max class major `69` (Java 25 <= 69), `0` hits for `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/api/`.
  - Runtime in-game test: **Not tested in game** (static bytecode, manifest, and JSON validation only).
- **Bundle / Compatibility Notes:** `setId` verified (`5` explicit + `79` `registerItem` + `1` `registerSimpleBlockItem`; `condition:null` removed).
