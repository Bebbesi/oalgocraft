# Hybrid Aquatic (`hybrid_aquatic`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/hybridlabs/hybrid-aquatic` (base ref: `26.3-1.8`)
- **License:** `ARR` (audit: `All Rights Reserved (ARR)`) — **private LAN server use / patch-only documentation; do not redistribute modified jar/assets.**
- **Artifact (LAN bundle):** `hybrid_aquatic-neoforge-26.4-1.8.0.jar` (7,800,235 B, `SHA-256: a228d0b8170540f827a839ed268eb6288fdc8ee065c382504b54817c15a6e847`)
- **Mod ID & Version:** `hybrid_aquatic` `1.8.0`
- **Declared Dependencies:** `neoforge` (required `[26.4,)`), `minecraft` (required `[26.4,26.5)`), `geckolib` (required `[5.6,)`), `curios` (optional `[18.0.0-beta.2,)`), `lithostitched` (required `[2.0.9,)`), `hapi` (required `[1.2.1,)`)
- **Static Verification (`oalgocraft-26.4-lan-bundle.zip`):**
  - `zipfile.ZipFile.testzip()`: `None` (PASS)
  - Bytecode scan: `1404` classes, max class major `69` (Java 25 <= 69), `0` hits for `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `net/fabricmc/api/`.
  - Runtime in-game test: **Not tested in game** (static bytecode, manifest, and JSON validation only).
- **Bundle / Compatibility Notes:** Requires `hapi` (`KotlinAddons-Suite-26.4.jar` already provides `hapi 1.2.1`). Optional mod recipes guarded with `neoforge:mod_loaded` (`ERR=0`).
