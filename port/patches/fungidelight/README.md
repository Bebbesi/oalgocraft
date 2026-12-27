# `FungiDelight-neoforge-26.4-1.3` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `FungiDelight-neoforge-26.4-1.3`
- **Version**: `26.4`
- **JAR**: `FungiDelight-neoforge-26.4-1.3.jar` (`232527` B, SHA-256 `3B84E6B49525D87292DB22CDCEB34C715C4830481F8784D05EFAA3BE9F1F76BF`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# fungidelight (Minecraft 26.4 / NeoForge 26.4.0.32-beta)

- Upstream: `MehdiNoui/fungidelight` (or repo cloned at `2bd1adf624`, branch `neoforge-1.21.1`)
- License: MIT (confirmed in `README.md` and `gradle.properties`; `MIT_LICENSE.txt` is the NeoForge MDK template notice). This patch contains code, build config, and migrated data JSONs only.
- Output jar: `FungiDelight-neoforge-26.4-1.3.jar` (35 classes, max class major 69, 473 entries)
- Verification: `check_jar.py` -> `OK`. Not tested in game.

## Changes
- Build/metadata: Gradle 9.9.4, Java 25, `net.neoforged.moddev` 2.0.150, NeoForge `26.4.0.32-beta`, `minecraft [26.4,26.5)`, `neoforge [26.4,)`, `loaderVersion [1,)`, `farmersdelight [1.3.0,)` required. Fixed upstream `[[dependencies.veggiesdelight]]` typo in `neoforge.mods.toml`. Compiled against `FarmersDelight-Suite-26.4.jar` and `JEI-Suite-26.4.jar`. Excluded datagen-only `ModConfiguredFeatures`, `ModPlacedFeatures`, `ModBiomeModifiers`, and unused `ModBrewingRecipes`.
- Access transformer: converted SRG field names to Mojmap names (`animal.chicken.Chicken`, `animal.pig.Pig`, `npc.villager.Villager`, `animal.parrot.Parrot`).
- Registries, blocks & items: `ResourceLocation` -> `Identifier`, `.setId(...)` on blocks/items/entities, `BlockSoundSets`, `ModConfig.Type.SYNCED`, `Consumables` + `ApplyStatusEffectsConsumeEffect` for food effects (`ModFoods`), `SpawnEggItem` with `Item.Properties.spawns(...)`, `Potion("burrowing", ...)`, `ModTags.Blocks.MUSHROOM_COLONY_GROWABLE_ON`, `BonemealSource.INTERACTION`, `updateShape` 8-arg with `ScheduledTickAccess`.
- Worldgen: flattened `CustomHugeMushroomFeature`, `HugeInkyCapFeature`, `HugeMorelFeature` to implement MC 26.4 `Feature` interface with `MapCodec.unit(...)` registered in `Registries.FEATURE_TYPE`, moved `HUGE_INKY_CAP_MUSHROOM`/`HUGE_MOREL_MUSHROOM` `ResourceKey<Feature>` to `ModFeatures`, flattened `ConfigurableRarityFilter` to implement `PlacementFilter` with `MapCodec` in `Registries.PLACEMENT_MODIFIER_TYPE`, `world.getMaxY()`.
- Entities & client rendering: migrated `Cow`/`MushroomCow` (`animal.cow.*`), `Pig` (`animal.pig.*`), `Wolf` (`animal.wolf.*`), `FDMCow` (`readyForShearing`/`shear`, `EntityTypes.COW.create(..., CONVERSION)`, `snapTo`, `setPermanentlyInvulnerable`, `ItemTags.COW_FOOD`), `CompoundTag.getLongOr`/`getBooleanOr`, `isSolidRender()`, `isClientSide()`, `getRandom()`, `WeakStomachEffect.applyEffectTick(ServerLevel, ...)`, `MobEffects.NAUSEA`. Ported `FDMCowRenderer` to `AgeableMobRenderer<FDMCow, MushroomCowRenderState, CowModel>` using `BabyCowModel`, `BlockModelResolver`, and vanilla `MushroomCowMushroomLayer`. Replaced `EntityRenderersEvent.RegisterRenderers` with `DependentDeferredRegister.createEntityRenderers` in `ModClientSetupEvents` (client-only).
- Data & trades: migrated 19 loot tables, 30 recipes, 8 `configured_feature` -> `feature`, and 8 villager/wandering trader trades to data-driven `data/fungidelight/villager_trade/*.json` + `data/minecraft/tags/villager_trade/{farmer/level_3,wandering_trader/common}.json`. Generated 32 MC 26.4 `assets/fungidelight/items/*.json` locally during build (excluded from patch).

## Known limitations / omitted features
- `ModBrewingRecipes` was excluded (`RegisterBrewingRecipesEvent` was removed in 26.4; note it was also not registered on any bus in upstream `FungiDelight.java`).
- Villager/wandering trader config toggles (`ENABLE_VILLAGER_TRADES`, `ENABLE_WANDERING_TRADER_SELLS`) no longer apply since trades are data-driven JSONs in MC 26.4.
- `FDMCowRenderer.getTextureLocation` selects between `inky_cap_cow.png` and `morel_cow.png` using `state.entityType`.
- Not tested in game.

## Round 5 Build & Audit Verification
- **Staged JAR:** `out/jars_r5/FungiDelight-neoforge-26.4-1.3.jar` (`229370` B, `35` classes, `max_major=69`, SHA-256 `75eac91e369adc4633549a3777980f0d7fe5247c39ac371e3d6c96f7deddf5f9`)
- **Static checks:** `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` GL/GLFW/`GlStateManager`, `bad_png=0, non_mod4_atlas=0, oob_uv=0, bad_json=0, plural_tags=0, bad_recipe_unlocked=0, missing_item_defs=0, missing_en_us=0` (`en_us` keys: `55`).
- **Round 5 fixes applied:** Migrated 26 recipe_unlocked advancements (recipe -> recipes array); generated all 32 assets/fungidelight/items/*.json; added pack.mcmeta (104/129).
- **Live QA fix (`#1404`):** Added all 8 missing MC 26.4 `data/fungidelight/worldgen/feature/*.json` files (`huge_inky_cap_mushroom`, `huge_morel_mushroom`, `patch_inky_cap_mushroom` [`minecraft:overlay`], `patch_morel_mushroom` [`minecraft:overlay`], `patch_inky_cap_mushroom_colony` [`farmersdelight:wild_crop` + `minecraft:randomized_int`], `patch_morel_mushroom_colony`, `rooted_dirt_blob` [flattened `minecraft:ore`], `truffle_dirt_ore` [flattened `minecraft:ore`]). Updated JAR: `232757` B, `35` classes, `max_major=69`, SHA-256 `0ddc9b2eece4c9c9c3fbae51f0f7d898c4ef5e6de11c0b0203fc6cbd804cd039`.
