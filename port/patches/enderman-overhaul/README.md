# `endermanoverhaul` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `endermanoverhaul`
- **Version**: `2.0.3`
- **JAR**: `endermanoverhaul-neoforge-26.4-2.0.3.jar` (`1329008` B, SHA-256 `8159E4D30C2CB4771F68177A1DA07B45EBC12570C71F8C39BABA4E0A9B415040`)
- **Owning Suite**: `MobOverhaul-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Enderman Overhaul 2.0.3 — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **License**: All Rights Reserved (ARR) — private LAN use only, do not redistribute publicly.
- **Output JAR**: `out/jars_r5/endermanoverhaul-neoforge-26.4-2.0.3.jar`
- **Size**: `1,325,476` bytes (`112` classes, `max_major=69` / Java 25 `--release 25`)
- **SHA-256**: `1F0D52B97E5BF4CDCE261254CCF48B1FE40E23BB7141D990FA66D074D808ABE3`
- **Target stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25`, Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`).
- **Live dependencies**: `geckolib 5.6-alpha-1` (`GeckoLib-Suite-26.4.jar`), `resourcefullib 7.0.0` + `resourcefulconfig 7.0.0` (`AdAstra-Suite-26.4.jar`), optional `mekanismadditions 10.8.0` (`Mekanism-Suite-26.4.jar`).

## Changes Summary
- Updated single-loader NeoForge build to ModDevGradle `2.0.150`, Gradle `9.9.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`); excluded `datagen/**` from runtime JAR.
- Migrated all Java sources across entities, pets, summons, projectiles, pearls, tools, armor, HUD, particles, and optional Mekanism Additions baby enderman compat (`EnderMan` -> `Enderman`, `ResourceLocation` -> `Identifier`, `MobSpawnType` -> `EntitySpawnReason`, `EntityType.*` -> `EntityTypes.*`, `GameRules` -> `gamerules.GameRules`, `CompoundTag` -> `ValueInput`/`ValueOutput`/`TypedEntityData`, `ArmorMaterial` record + `EquipmentAssets`, `Item.Properties.setId(...).spawns(...)`, `BlockBehaviour.Properties.setId(...)`, `EntityType.Builder.build(ResourceKey)`, `InteractionResult`, `TooltipDisplay`, `hurtServer`, `doHurtTarget(ServerLevel, ...)`, `isSwinging()`, `isBrightOutside()`, `sendOverlayMessage`, `Prediction.SERVER_ONLY`, `PoseStack.rotateDegrees`, `SingleQuadParticle`, `GuiGraphicsExtractor`).
- Migrated all renderers & layers from GeckoLib 4 (`software.bernie.geckolib.*`) to GeckoLib 5 (`com.geckolib.*`, `EndermanRenderState`, `EndermanRenderTickets`, `SubmitNodeCollector`, `BoneSnapshots`, `PerBoneRender` with `MovingBlockRenderState`, `RenderTypes.eyes`).
- Registered entity renderers and particle providers via `RegisterEvent` on `ClientRegistries.ENTITY_RENDERER` and `ClientRegistries.PARTICLE_PROVIDER`; HUD flash overlay on `RenderHudEvent.Post`.
- Updated ResourcefulConfig 7 annotations (removed obsolete `type = EntryType.*`).
- Updated all 3 mixins (`EnderManMixin`, `IronGolemMixin`, `LivingEntityMixin`) for MC 26.4 targets (`isBeingStaredBy`, `IronGolem#lambda$registerGoals$0(LivingEntity, ServerLevel)`, `blockUsingItem`) with `compatibilityLevel: "JAVA_25"`.
- Moved GeckoLib assets to `assets/endermanoverhaul/geckolib/models/` and `assets/endermanoverhaul/geckolib/animations/`, generated `assets/endermanoverhaul/items/*.json`, updated `pack.mcmeta` (`min_format: 104, max_format: 129`) and `META-INF/neoforge.mods.toml`.
- Migrated all 19 loot tables to MC 26.4 schema (`modifier`, `type`, `condition`, `minecraft:entity_type`, `items` tag field, integer `rolls`/`min`/`max`) and all 18 `neoforge:add_spawns` biome modifiers to `WeightedList<SpawnerData>` (`spawners: [{type, count, weight}]`).

## Verification
- `python toolchain/verify_jar.py --skip-links out/jars_r5/endermanoverhaul-neoforge-26.4-2.0.3.jar` -> `PASS, 112 classes, max_major=69, errors=0, warnings=0`
- Static audit: `bad_png=0, non_mod4=0, oob_uv=0, bad_json=0, empty_en_us=0 (135 keys), gl_hits=0, bad_lt=0, bad_bm=0, bad_rec=0`.
- Not tested in live Minecraft client.
