# Falling Leaves (NeoForge) (`fallingleavesforge`)

- **Upstream MC:** `26.3` (`Cheaterpaul/fallingleaves`, branch `neo/26.3`)
- **Target MC:** `26.4` / NeoForge `26.4.0.32-beta` / JDK 25 / Gradle `9.9.4` / ModDevGradle `2.0.150`
- **License:** `LGPL-3.0-only`
- **Built jar:** `fallingleaves-1.0.0-Snapshot.jar` (193,156 bytes, SHA256 `04fd22e45018d2c6694442744abc4c597b70abfb97a71ccc83221fc0810590e8`, client-only)
- **Bytecode GL/GLFW scan:** 64 classes, **0 hits** (**PASS**)
- **Status:** **BUILT**

## Changes (`changes.patch.txt`)
- Bumped `minecraft_version=26.4`, `minecraft_version_range=[26.4,26.5)`, `neo_version=26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`.
- `FallingLeafParticle.java`: updated `RenderPipelines` import to `net.minecraft.client.renderer.pipeline.RenderPipelines` and `SingleQuadParticle.Layer` to the new pipeline-provider lambda using `ParticleRenderPipelineVariant.TRANSLUCENT`.
- `LeafProvider.java`: updated `new TextureAtlas(Minecraft.getInstance().getTextureManager(), RenderSettings.LEAVES_ATLAS)` and dropped the removed manual `TextureManager.register(...)` call.
- `EventHandler.java`: replaced removed `EnumArgument` / `SharedSuggestionProvider` with Brigadier `StringArgumentType.word()` + `builder.suggest(...)`.
- `ClientLevelMixin.java`: updated dummy `super(...)` call to MC 26.4 `Level` constructor (6 params).
- `LeafLoader.java`: removed the obsolete `GatherDataEvent.Client` datagen listener (generated resources are already committed).
- `fallingleaves.mixins.json`: removed unused `"refmap": "fallingleaves.refmap.json"` (Mojmap MC 26.4 uses no refmap; silences missing refmap boot WARN).
