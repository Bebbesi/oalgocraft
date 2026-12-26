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
