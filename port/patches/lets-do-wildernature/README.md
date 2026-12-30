# lets-do-wildernature — MC 26.4 / NeoForge 26.4.0.32-beta Port Notes

- **Status:** PORTED & BUILT LOCALLY (not redistributed in git due to `LicenseRef-Custom` / `Custom` license)
- **Source:** `https://github.com/Let-s-Do-Collection/WilderNature`
- **License:** `LicenseRef-Custom` (`Custom` in `neoforge.mods.toml`)
- **Output JAR (staged in `_build/port-26-jars/`):** `letsdo-wildernature-neoforge-26.4-1.1.8.jar`
- **Workspace:** `_build/port-src-lan/projects/lets-do-wildernature`
- **GL Scan:** `GL_SCAN=0/0/0/0/0 GL11=0`

## Summary of Port Changes
- Ported to Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Architectury `[23.0,)`, and `foundation` `[1.1.0,)` (with optional `curios` `[18.0,)`).
- Migrated all 23 animal models & 18 renderers + 6 held-item layers (`WilderNatureEntityRenderState`, pre-baked `KeyframeAnimation`), `GlowingBlockRenderer`, 8 `SingleQuadParticle` particles, `BountyBoardRenderer`/`HollowCacheRenderer`/`CompletionistBannerRenderer`, `FurCloakLayer`/`CuriosClientCompat` (plus `curios:head` & `curios:back` tags), and `BountyBoardScreen`/`FieldGuideScreen` (`GuiGraphicsExtractor`).
- Migrated `BountyBoardNetworking` (`CustomPacketPayload` records), `BountyBoardMenu`/`FieldGuideMenu` (`ExtendedMenuDataProvider`), `SavedDataType`, NeoForge `furnace_fuels` data map, `TrufflingRecipe`, `AddAnimalsBiomeModifier` (`SpawnPlacementsRegistry`), `ConfigRarityFilter` (`PlacementFilter`), blocks/block entities (`ValueInput`/`ValueOutput`, `ContainerUser`, `affectNeighborsAfterRemoval`), and entity AI goals/combat (`hurtServer`, `doHurtTarget(ServerLevel, Entity)`).
- Generated `assets/wildernature/items/*.json` (63 items including `bison_horn` `using_item` condition & `burrow` grass tint), migrated worldgen (`configured_feature` -> `feature` + `placed_feature` expansion, including `termite_mound.json` `would_survive` `BlockState` `"id"`), and updated all 31 recipes to MC `26.4` `Ingredient` syntax.
- No source code, patches, or JAR artifacts are committed to this repository due to `ARR` / `Custom` licensing.


### Live R3 Boot & 26.4 Schema Fixes
- `neoforge.mods.toml`: Relaxed optional `curios` `versionRange` from `[18.0,)` to `[18.0.0-alpha,)` to match `18.0.0-beta.2+26.4`.

### Live REBOOT_W31_BATCH2 Fixes
- `ArmorMaterialRegistry`: Raised `STYLIN_HAT` enchantment value from `0` to `15` (`IllegalArgumentException: Enchantment value must be positive`).
- `BountyBoardNetworking` & `ClientBountyBoardNotes`: Moved `Minecraft.getInstance()` sync handler into `ClientBountyBoardNotes.applySync`.
- Loot tables (`chests/hollow_cache.json`): Added `"type": "minecraft:uniform"` to `rolls` and `count` `NumberProvider` ranges.

### Live REBOOT_W31_BATCH3 Fixes
- `TrufflingRecipe.CODEC`: Removed `.filter(ingredient -> !ingredient.isEmpty())` from `Ingredient.CODEC.listOf().flatXmap(...)` so `RegistryDataLoader` does not evaluate `#wildernature:truffles` before datapack tags bind.

## Client Vulkan Boot Fix (2026-12-17)
- `WilderNatureClient` & `WilderNatureClientNeoForge`: moved `ArmorModels.register(..., STYLIN_PURPLE_HAT.get())` out of `registerEntityModelLayer()` (`preInitClient()` on `RegisterEvent`) into `onInitializeClient()` (`FMLClientSetupEvent`), and guarded `WilderNatureClientNeoForge.onClientSetup(RegisterEvent)` on `Registries.BLOCK` so `preInitClient()` does not run on `minecraft:attribute` or register duplicate `ClientRegistryEntries` across every registry event.

## Client Vulkan Boot Batch 2 Fix (2026-12-17)
- `WilderNatureClient`: moved all 11 `ParticleProviderRegistry.register(...)` calls (`SLEEPING`, `ALERT`, `QUESTION`, `DENY`, `TRUST_POSITIVE`, `TRUST_NEGATIVE`, `LOVE`, `CACHE_OPEN`, `CACHE_CLOSE`, `SHEARED_WOOL`, `BURST_OF_EXPERIENCE`) out of `onInitializeClient()` (`FMLClientSetupEvent`, which runs after `ClientRegistries.PARTICLE_PROVIDER` freezes) into `registerParticles()` called from `preInitClient()` (`RegisterEvent(Registries.BLOCK)`), ensuring `ParticleResources.instantiateSpriteParticleRegistration` registers all 11 providers into `ClientRegistries.PARTICLE_PROVIDER`.

## Client EntityRenderDispatcher Animation Bake Fix (2026-12-17)
- Added `AnimationHelper.bake(AnimationDefinition, ModelPart)` using `root.createPartLookup()` to filter `definition.boneAnimations()` to bones present in the baked `ModelPart` before calling `AnimationDefinition.bake(root)`.
- Updated `TermiteModel` (`booty` absent from model), `SwiftFoxModel` (`leftEar`/`rightEar` cubes merged into `head`), and `SquirrelModel` (`base` unused legacy root bone) to bake animations via `AnimationHelper.bake(...)`, preventing MC 26.4 `KeyframeAnimation.bake` `IllegalArgumentException: Cannot animate ..., which does not exist in model`.
- Verified all `23/23` `wildernature` entity models (`getTexturedModelData().bakeRoot()` + constructor) pass live JVM bake verification against MC 26.4.

## Bounty Board Screen Size Fix (2026-12-29)
- `BountyBoardScreen`: passes its size (`276x166`) to the `AbstractContainerScreen` constructor. `imageWidth`/`imageHeight` are final in MC 26.4 and the port had dropped them, so the screen was drawn as `176x166`. Applied to `LetsDo-Suite-26.4.jar` by `port/tools/patch_bounty_board_screen_size_26_4.py`.
