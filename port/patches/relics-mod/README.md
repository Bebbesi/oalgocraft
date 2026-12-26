# Relics (`relics`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/Octo-Studios/relics` (base ref: `1.21.1`)
- **License:** `All Rights Reserved` (audit: `All Rights Reserved (LicenseRef-All-Rights-Reserved)`) — **private LAN server use / patch-only documentation; do not redistribute modified jar/assets.**
- **Artifact (LAN bundle):** `relics-neoforge-26.4-0.12.15.jar` (4,764,785 B, `SHA-256: fdb679fb9972a2673ebf3caab68d239491b294d20ae2cc0effef457700791f09`)
- **Mod ID & Version:** `relics` `0.12.15`
- **Declared Dependencies:** `minecraft` (required `[26.4,26.5)`), `neoforge` (required `[26.4,)`), `curios` (required `[18.0.0-beta.2+26.4,)`), `shatterlib` (required `[0.7.0-beta.7+26.4,)`)
- **Static Verification (`oalgocraft-26.4-lan-bundle.zip`):**
  - `zipfile.ZipFile.testzip()`: `None` (PASS)
  - Bytecode scan: `504` classes, max class major `69` (Java 25 <= 69), `0` hits for `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/api/`.
  - Runtime in-game test: **Not tested in game** (static bytecode, manifest, and JSON validation only).
- **Bundle / Compatibility Notes:** NeoForge range lowered to `[26.4,)` for `26.4.0.32-beta`; `setId` verified on 26/26 items + `RelicsBlocks`. Uses live `shatterlib`/`curios`/`geckolib`.
