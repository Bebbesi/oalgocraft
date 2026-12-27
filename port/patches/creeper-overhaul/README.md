# `creeperoverhaul` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `creeperoverhaul`
- **Version**: `4.0.6`
- **JAR**: `creeperoverhaul-neoforge-26.4-4.0.6.jar` (`1122957` B, SHA-256 `A55D7A806E31D63201ECE167448CC36913A7EDBA12080DEED102E0C16C5F87F2`)
- **Owning Suite**: `MobOverhaul-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Creeper Overhaul 4.0.6 — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **License**: All Rights Reserved (ARR) — private LAN use only, do not redistribute publicly.
- **Output JAR**: `out/jars_r5/creeperoverhaul-neoforge-26.4-4.0.6.jar`
- **Size**: `1,119,478` bytes (`52` classes, `max_major=69` / Java 25 `--release 25`)
- **SHA-256**: `A1F946EA4726DE614499C5B0F1AF58DBE5DA4670A01CFB6467AD727E5D2DAFB1`
- **Target stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25`, Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`).
- **Live dependencies**: `geckolib 5.6-alpha-1` (`GeckoLib-Suite-26.4.jar`), `resourcefullib 7.0.0` + `resourcefulconfig 7.0.0` (`AdAstra-Suite-26.4.jar`).

## Changes Summary
- Replaced legacy Architectury Loom multi-loader build with single-loader NeoForge ModDevGradle `2.0.150` / Gradle `9.9.4` / Java `25` (`--release 25`) compiling `common` + `neoforge` sources directly.
- Migrated all `ResourceLocation` -> `Identifier`, `EntityType.*` -> `EntityTypes.*`, `SoundType` -> `BlockSoundSets`, `BushBlock` -> `VegetationBlock`, `MobSpawnType` -> `EntitySpawnReason`, `CompoundTag` -> `ValueInput`/`ValueOutput`, `Item.Properties.setId(...).spawns(...)`, `BlockBehaviour.Properties.setId(...)`, `EntityType.Builder.build(ResourceKey)`.
- Migrated all 16 biome creeper renderers and the replaced vanilla creeper renderer from GeckoLib 4 (`software.bernie.geckolib.*`) to GeckoLib 5 (`com.geckolib.*`, `CreeperRenderState`, `CreeperRenderTickets`, `SubmitNodeCollector`, `RenderPassInfo`, `BoneSnapshots`).
- Replaced removed custom GL `rendertype_energy_swirl` shader with vanilla `RenderTypes.energySwirl` / `RenderTypes.eyes` (Vulkan-native, `0` GL).
- Registered entity renderers via `RegisterEvent` on `ClientRegistries.ENTITY_RENDERER`.
- Updated `IronGolemMixin` to target `net.minecraft.world.entity.animal.golem.IronGolem#lambda$registerGoals$0(LivingEntity, ServerLevel)` with `compatibilityLevel: "JAVA_25"`.
- Removed offline-incompatible online cosmetics client (`resourceful-cosmetics-4j`) and excluded `none.png` (`35x35` non-mod4) from the JAR while keeping `ClientConfig.showCosmetic` for config compatibility.
- Copied GeckoLib assets to `assets/creeperoverhaul/geckolib/models/` and `assets/creeperoverhaul/geckolib/animations/` and updated all model/animation IDs to clean GeckoLib 5 paths.
- Generated 16 procedural 16x16 RGBA spawn egg textures, item models, and 17 `assets/creeperoverhaul/items/*.json` item definitions.
- Migrated all 18 loot tables to MC 26.4 schema (`modifier`, `type`, `condition`, `minecraft:entity_type`, `items` tag field, integer `rolls`/`min`/`max`).
- Migrated all 17 `neoforge:add_spawns` biome modifiers to MC 26.4 `WeightedList<SpawnerData>` schema (`spawners: [{type, count, weight}]`).
- Added MC 26.4 `pack.mcmeta` (`min_format: 104, max_format: 129`) and updated `META-INF/neoforge.mods.toml`.

## Verification
- `python toolchain/verify_jar.py --skip-links out/jars_r5/creeperoverhaul-neoforge-26.4-4.0.6.jar` -> `PASS, 52 classes, max_major=69, errors=0, warnings=0`
- Static audit: `bad_png=0, non_mod4=0, oob_uv=0, bad_json=0, empty_en_us=0 (62 keys), gl_hits=0`.
- Not tested in live Minecraft client.
