# `enderscape` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `enderscape`
- **Version**: `3.0.7`
- **JAR**: `enderscape-neoforge-26.4-3.0.7.jar` (`103981293` B, SHA-256 `5D9282D03F9470365DAE33F6EDC0943E4FBA9179B275CDD4BA27D521896632D5`)
- **Owning Suite**: `Biomes-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Enderscape — Minecraft 26.4 Port to NeoForge (Code & Data Only)

- **Upstream repository:** `https://github.com/Penumbra-MC/Enderscape`
- **Base commit:** `6d1f0cb7b9dd08145c237858d0bfb51d50554bef` (already targeting MC `26.4` on Fabric)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, `net.neoforged.moddev` `2.0.150`, Java `25` (`--release 25`), native Vulkan renderer (`0` OpenGL/GLFW/`GlStateManager`)
- **Artifact built locally:** `out/jars_r5/enderscape-neoforge-26.4-3.0.7.jar` (613 classes, max class major 69, `verify_jar.py` -> `PASS` with `0` errors, `check_jar_links.py` -> `rc=0`, `613 changed classes, 0 new problems`)
- **Asset/JSON/Lang audit:** `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `bad_json=0`, `en_us_keys=839` (`100%` block/item coverage: `missing_block_lang=0`, `missing_item_lang=0`)
- **License note:** `LICENSE.md` licenses all non-asset files (code, data, build scripts) under MIT, while `./src/main/resources/assets/` remains All Rights Reserved. This patch contains **code and data changes only** (zero assets).
- **Runtime status:** **Built & statically/bytecode-link verified; not launched in game.**

## Required & Optional Dependencies (Verified Against Live 26.4 Pack Suites)
- `lithostitched` `[2.0.0,)` — compiled and verified against live `Worldgen-Suite-26.4.jar` (`lithostitched 2.0.8+beta1`). All 4 Lithostitched worldgen modifier types used by Enderscape (`set_dimension_attributes`, `set_material_rule`, `set_timeline_tracks`, `add_features`) match `2.0.8+beta1` codecs verbatim.
- `yet_another_config_lib_v3` `[3.9.5,)` — compiled and verified against live `SharedLibs-Suite-26.4.jar` (`3.9.12+26.4-neoforge`).
- `JEI-Suite-26.4.jar` (optional compile-time).

## Round 5 Audit & Fixes Applied
1. **Live suite compile wiring (`build.gradle`)**: Wired `compileOnly` to `Worldgen-Suite-26.4.jar`, `SharedLibs-Suite-26.4.jar`, and `JEI-Suite-26.4.jar` when `packModsDir`/`OALGO_MODS_DIR` is set, verifying direct API compatibility with live `lithostitched 2.0.8+beta1` and `yacl 3.9.12`.
2. **Client-only mixin side safety (`enderscape.client.mixins.json`)**: Moved `renderer.EntityRenderersMixin` and `renderer.RenderPipelinesMixin` from `"mixins"` to `"client"` so dedicated servers do not attempt to load client-only renderer mixins.
3. **Nullscape / BetterEndIsland / DistantHorizons 3.4.1 / SeedGen 0.9.1 audit**:
   - `Enderscape`'s built-in datapack `enderscape:new_terrain` (`Pack.Position.TOP`, enabled by default via `defaultDataPackNewTerrain = true`) atomically provides `dimension/the_end.json`, `dimension_type/the_end.json` (`min_y: -64, height: 384`), and `worldgen/noise_settings/end.json`, taking clean atomic precedence over `Nullscape`'s End override in `Worldgen-Suite-26.4.jar` with no mismatched `min_y`/height or noise settings.
   - `WorldDimensionsMixin` / `WorldDimensions$1Entry` and `ClimateParameterListMixin` (`Climate$ParameterList.validate`) verified against MC 26.4 bytecode.
   - `EnderscapeDensityFunctionTypes.DistanceFromCenterGradient` implements MC 26.4 `DensityFunction` (`compileSampler`/`sampleVolume`/`sampleValue`) cleanly without `NoiseChunk` assumptions (safe for DH/SeedGen worker threads).
   - `EndGatewayFeatureMixin` uses `@Inject(method = "place", at = @At("HEAD"), cancellable = true)`, coexisting safely without crash alongside `BetterEndIsland`'s `EndGatewayFeatureMixin`.

## Summary of Port Changes (Fabric 26.4 -> NeoForge 26.4)
- **Build & metadata:** Replaced Fabric Loom with `net.neoforged.moddev` `2.0.150` targeting Java 25 / NeoForge `26.4.0.32-beta`, merging `src/main/java` and `src/client/java` (excluding `**/datagen/**` and `**/plugins/rrv/**`), resources `src/main/resources`, `src/client/resources`, `src/main/generated` (excluding `fabric.mod.json`, `enderscape.accesswidener`, `.cache/**`). Added `META-INF/neoforge.mods.toml` (`minecraft [26.4,26.5)`, `neoforge [26.4,)`, `loaderVersion [1,)`).
- **Access Widener -> AT:** Converted `enderscape.accesswidener` to `META-INF/accesstransformer.cfg` plus 5 AT entries (`PoiTypes.register`, `Blocks.litBlockEmission`, `Blocks.leavesProperties`, `Blocks.flowerPotProperties`, `RenderPipelines.precompiled`).
- **Entrypoint, networking, attachments, worldgen, JEI:** Added `EnderscapeNeoForge`, migrated 11 clientbound / 2 serverbound payloads to `PayloadRegistrar`, replaced all 23 Fabric attachments with NeoForge `AttachmentType`, and replaced `EnderscapeBiomeModifications` with a NeoForge `BiomeModifier`.

## Known Limitations / Caveats
- **Not launched or tested in game.**
- Fabric `TheEndBiomes` highland/midland/barrens injection calls were removed (terrain biome placement depends on Enderscape's `new_terrain` datapack / `lithostitched`).
- Flammable block registrations (`FlammableBlockRegistry`) and dynamic registry aliases (`DynamicRegistrySetupCallback`) were removed.
- `EnderscapeJEI` queries `ServerLifecycleHooks.getCurrentServer()`, so recipe lists populate in single-player / integrated server and are empty on dedicated remote servers.
- `MobSpawnSettings.Builder.addMobCharge`, `VoidLachrymaFluid` Fabric fluid physics hooks, and `Fluid.Properties.itemEntityMovementMultiplier` were removed/plain-method retained.
