# Display Delight (`displaydelight`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/jkvin114/display-delight-neoforge` (base ref: `main`)
- **License:** `https://github.com/jkvin114/display-delight-neoforge/blob/main/LICENSE` (audit: `LGPL-3.0-or-later`) — **private LAN server use / patch-only documentation; do not redistribute modified jar/assets.**
- **Artifact (LAN bundle):** `displaydelight-neoforge-26.4-1.7.0.jar` (1,248,500 B, `SHA-256: ebb5dbf5d78aa5599c639012dc713946b10210fee157455944b98752a329c9c3`)
- **Mod ID & Version:** `displaydelight` `1.7.0`
- **Declared Dependencies:** `neoforge` (required `[26.4,)`), `minecraft` (required `[26.4,26.5)`), `farmersdelight` (optional `[1.0.0,)`)
- **Static Verification (`oalgocraft-26.4-lan-bundle.zip`):**
  - `zipfile.ZipFile.testzip()`: `None` (PASS)
  - Bytecode scan: `40` classes, max class major `69` (Java 25 <= 69), `0` hits for `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/api/`.
  - Runtime in-game test: **Not tested in game** (static bytecode, manifest, and JSON validation only).