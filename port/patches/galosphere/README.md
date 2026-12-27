# `galosphere` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `galosphere`
- **Version**: `26.4-1.4.2`
- **JAR**: `galosphere-neoforge-26.4-26.4-1.4.2.jar` (`34791598` B, SHA-256 `80C023398F1801BE7724F04CBFF0058E42871865FA4D97B8082337CA2C6C6E88`)
- **Owning Suite**: `Biomes-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Galosphere (`galosphere`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/0rc1nus/Galosphere-Main` (base ref: `neoforge-1.21`)
- **License:** All Rights Reserved (private LAN server use, patch-only documentation; do not redistribute modified jar/assets).
- **Mod ID & Version:** `galosphere` `26.4-1.4.2`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25` (`--release 25`, bytecode major `69`, `0` GL/GLFW/`GlStateManager`)
- **Built Artifact:** `galosphere-neoforge-26.4-26.4-1.4.2.jar` (`268` classes, `max_major=69`, `verify_jar.py` PASS `errors=0, warnings=0`, `bad_png=0, non_mod4=0, oob_uv=0, bad_json=0, leg_loot=0, leg_adv=0, en_us=244`)

## Summary of 26.4 Changes
- Migrated Gradle/ModDevGradle to `2.0.150` / Gradle `9.9.4` / Java `25`, NeoForge `26.4.0.32-beta`, `pack.mcmeta` (`min_format: 104, max_format: 129`), `neoforge.mods.toml` (`[26.4,)` / `[26.4,26.5)`).
- Migrated all entities, Brain/Activity/Sensor/Task AI (`Brain.Packed`, `Brain.ActivitySupplier`, 4-arg `Brain.addActivity`, `ValueInput`/`ValueOutput`, `hurtServer`, `doHurtTarget(ServerLevel, Entity)`), menus (`Slot.Section`), screens (`GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`), particles (`SingleQuadParticle`, `BreakingItemParticle.ItemParticleProvider`), models (`EntityModel<RenderState>`, `KeyframeAnimation`), and entity/block-entity renderers (`SubmitNodeCollector`, `DependentDeferredRegister`).
- Removed obsolete 1.21.1 `ChorusFruitItemMixin` and 3 pre-RenderState client renderer mixins (`LivingEntityRendererMixin`, `PlayerItemInHandLayerMixin`, `PlayerRendererMixin`); updated `LivingEntityMixin`, `ShulkerBoxBlockEntityMixin`, and `LightningBoltMixin` to MC 26.4 APIs.
- Migrated all 116 loot tables to MC 26.4 schema (`condition`/`modifier`/`type`, int `rolls`) and all recipe advancements (`recipes` array).
- **Worldgen / TerraBlender / DH 3.4.1 + SeedGen 0.9.1 Audit:** Injects its 3 underground cave biomes (`crystal_canyons`, `lichen_caves`, `pink_salt_caves`) via `OverworldBiomeBuilderMixin.addUndergroundBiomes` (standard `MultiNoiseBiomeSource` climate parameter points), avoiding any TerraBlender region weight conflicts with OTBWG/BoP/Terralith/Tectonic/DarkerDepths and remaining 100% compatible with Distant Horizons 3.4.1 + SeedGen 0.9.1.
