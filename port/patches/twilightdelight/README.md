# `twilightdelight-3.2.10-mc26.4` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `twilightdelight-3.2.10-mc26.4`
- **Version**: `26.4`
- **JAR**: `twilightdelight-3.2.10-mc26.4.jar` (`1758863` B, SHA-256 `3A2A29E0D90C67AFCE615D227108D5D6039A25AA0AD66F0050A8272473FEB69F`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Twilight's Flavors & Delight (`twilightdelight`) — MC 26.4 / NeoForge 26.4 Port

- **Source base**: `twilightdelight` `3.2.10` (plus runtime `init/data` classes decompiled via Vineflower for `LangData`, `TagRef`, `TDLootConditions`, `TDModConfig`)
- **Output JAR**: `out/jars_r4/twilightdelight-3.2.10-mc26.4.jar`
- **Byte size**: `1,757,118` B
- **Classes**: `122` (`max_major=69`, Temurin JDK `25.0.5.1+2-LTS`, `--release 25`)
- **SHA-256**: `751ED0F3F2506A1968DC1691551F4BC248BB16D2B1B85889EE95543865EF939A`
- **Verification**: `verify_jar.py --skip-links` -> `PASS (errors=0, warnings=0, max_major=69)`
- **Static audit**: `bad_png=0, non_mod4=0, oob_uv=0, bad_json=0, gl_hits=0, old_ebs=0, old_recipe_adv=0, old_blockstate=0, legacy_dirs=0, bad_glm=0, bad_lt_keys=0, bad_rec_ing=0, en_us_keys=310, blockstates=102 (missing_block_lang=0), model_items=191 (missing_item_defs=0)`

## Key Changes
1. **Metadata & Packaging**
   - Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `farmersdelight="[1.3,)"`, `twilightforest="[4.7.3032,)"`).
   - Updated `pack.mcmeta` (`pack_format=104`, `min_format=[104, 0]`, `max_format=[129, 0]`).
   - Emptied `META-INF/accesstransformer.cfg` (omitted from JAR) by replacing `validBlocks` mutation with `BlockEntityTypeAddBlocksEvent`.
   - Compiled against live `FarmersDelight-Suite-26.4.jar`, `TwilightForest-Suite-26.4.jar`, `Abnormals-Suite-26.4.jar` (`neapolitan`), `Create-Suite-26.4.jar`, `JEI-Suite-26.4.jar`, `SharedLibs-Suite-26.4.jar`, `KubeJS-Suite-26.4.jar`, and `Curios-Suite-26.4.jar`.
2. **Self-Contained L2 Shim & Dead Code Removal**
   - Added minimal self-contained shim under `dev.xkmc.twilightdelight.l2` (`L2Registrate`, `SimpleEntry`, `Reg`, `SR`, `Val`, `CdcReg`, `CdcVal`, `ConfigInit`, `Wrappers`, `Proxy`, `ClientRenderEffect`, `FirstPlayerRenderEffect`, `DelayedEntityRender`, `BaseRecipe`, `AbstractShapedRecipe`) — zero split packages with `dev.xkmc.l2core`/`l2serial`.
   - Fixed `SimpleEntry` to use `holder.key()` / `entry.key()` (`Holder.Reference.key()`).
   - Removed unused/datagen/obsolete files (`FoodTwilight`, `PatchouliLang`, `ThirstCompat`, `TGCompat`, `SimpleFrozenRecipeBuilder`, `ModFilePackResources`, `TrophyRenderUtil`, `LootTableProviderMixin`, `TDLootTableAccessor`, `AddItemModifierAccessor`, `CuttingBoardRendererMixin`, `KeepRichSoilTreeMixin`, `package-info.java`).
3. **MC 26.4 / NeoForge 26.4 Gameplay & Registry APIs**
   - Fixed **all** block registrations in `TDBlocks` and all 8 feast block classes (`ChaosStewBlock`, `DeliciousInMazeBlock`, `FierySnakesBlock`, `GhastlingMousseCakeBlock`, `LilyChickenBlock`, `MeefWellingtonBlock`, `SaucyGrilledNagaBlock`, `YetiBorschtBlock`) to pass Registrate's `Properties p` or call `.setId(blockKey(name))` on `Properties.ofFullCopy(...)` so no block crashes with `Block id not set`.
   - Updated `TreeGrower` constructor for `ironwood_sapling` to the MC 26.4 4-arg signature with `TreeConfig.CF_IRONWOOD`.
   - Updated `TDEntities.FRAGILE_SNOWFLAKE` to explicit `<FragileSnowflakeEntity>entity(..., FragileSnowflakeEntity::new, ...)` with `ThrownItemRenderer::new`.
   - Updated `FragileSnowflakeEntity` (`setPermanentlyInvulnerable(false)`), `NagaMeatModifier` (`context.getOptional(...)`), `TDMetalIceCreamItem` / `MetalFoodItem` (`SoundEvents.ANVIL_LAND`), and `CookingPotMenuMixin` (`player.isWithinBlockInteractionRange(pos, 4.0)`).
   - Fixed `MobEffects` constants (`HEALTH_BOOST`, `INSTANT_HEALTH`, `INSTANT_DAMAGE`, `SLOWNESS`, `NAUSEA`, etc.), `BlockSoundSets`, `PushReaction.POPPED`, `EntityTypes.ITEM`, and `Consumables` / `UseRemainder`.
   - Fixed dedicated-server `NoClassDefFoundError: AbstractClientPlayer` in `RangeRenderEffect.onClientLevelRender` and `FirstPlayerRenderEffect.onClientLevelRender` by changing the descriptor parameter from `net/minecraft/client/player/AbstractClientPlayer` to `net/minecraft/world/entity/player/Player` (pure CP patch on `major=69` classfiles; zero callers outside those 2 classes).
   - Fixed `TDItems.lambda$simpleFood$0` `NullPointerException: Components not bound yet` during `minecraft:item` `RegisterEvent` by replacing `props.component(DataComponents.USE_REMAINDER, new UseRemainder(ItemStackTemplate.fromNonEmptyStack(cont.getDefaultInstance())))` with `props.usingConvertsTo(cont)` (compiled remotely on `qa-host-a` with `C:\jdk-25\bin\javac.exe --release 25`).
   - Fixed `TwilightDelight.modifyDefaultComponent` `IllegalStateException: Cannot get config value before config is loaded` by guarding `Configuration.ENABLE_STACKABLE_SOUP_ITEMS.get()` with `Configuration.COMMON_CONFIG != null && Configuration.COMMON_CONFIG.isLoaded()`, and replaced `ItemStackTemplate.fromNonEmptyStack(Items.BOWL.getDefaultInstance())` with `new ItemStackTemplate(Items.BOWL)` (compiled remotely on `qa-host-a` with `C:\jdk-25\bin\javac.exe --release 25`).
4. **Mixin Safety Audit (verified against live MC 26.4 & `FarmersDelight-Suite-26.4.jar` bytecode)**
   - Retained 8 verified mixins in `twilightdelight.mixins.json` (`JAVA_25`).
   - Removed 3 broken/unused mixins: `ItemAccessor` (unused, `craftingRemainingItem` changed to `ItemStackTemplate`), `KeepRichSoilGiantTreeMixin` (`Feature.isGrassOrDirt` removed in MC 26.4), `AbstractCookingRecipeMixin` (`AbstractCookingRecipe.assemble` removed).
   - Fixed `CookingPotBlockEntityMixin`: changed `@WrapOperation` target descriptor from `ItemStack;is(Item)Z` to `ItemStack;is(Ljava/lang/Object;)Z` (matches live bytecode) and replaced `recipe.value().assemble(null)` with `recipe.value().getResultItem(this.level.registryAccess())`.
   - Fixed `CuttingBoardBlockEntityMixin`: changed `@ModifyReturnValue` from `ordinal = 1` (early empty return in MC 26.4) to `@At("RETURN")` guarded by `original.isPresent()`.
5. **Data & Schema Migrations**
   - Renamed `worldgen/configured_feature/` -> `worldgen/feature/`, updated worldgen `BlockState` JSON (`Name`/`Properties` -> `id`/`properties`).
   - Migrated `183` `recipe_unlocked` advancements (`recipe` -> `recipes` array).
   - Migrated all `31` `data/twilightdelight/loot_modifiers/*.json` files to NeoForge 26.4 GLM schema (`"conditions"` -> `"condition"` / `minecraft:all_of`, recursive `"condition"` -> `"type"`).
   - Migrated all `103` `data/twilightdelight/loot_table/**/*.json` files to MC 26.4 schema (`"conditions"` -> `"condition"`, `"functions"` -> `"modifier"` single or array, recursive `"condition"`/`"function"` -> `"type"`, `"minecraft:block_state_property"` -> `"minecraft:match_block"` with `"blocks"`/`"state"`).
   - Migrated `34` `data/twilightdelight/recipe/**/*.json` files converting legacy `{"tag": "..."}` / `{"item": "..."}` ingredients/tools (including cutting recipe `"tool": "#c:tools/knife"`) to MC 26.4 string format.
   - Verified `neoforge:conditions` uses only `neoforge:mod_loaded` and registered `twilightdelight:item_absent`.

## Status & Caveats
- Not tested in-game yet; ready for fusion into `FarmersDelight-Suite-26.4.jar` and QA verification.
- The 8 item model JSONs without matching `item.twilightdelight.*` lang entries (`antler_bow_pulling_0/1/2`, `book`, `chaos_ink_drink_stage1/2/3`, `wrought_iron_sword_base`) are internal model variants, not registered items.

## Round 36/37 RegistryDataLoader Fixes
- `data/twilightdelight/worldgen/feature/tree/ironwood_tree.json`: flattened `config` to top level (matching `DarkCanopyTreeFeature.MAP_CODEC` wrapping `TreeFeature.CODEC` directly), added `below_trunk_provider: "minecraft:soil_beneath_tree"`, converted `minecraft:weighted_state_provider` -> `minecraft:weighted`, unwrapped `minecraft:simple_state_provider` -> inline block states, dropped `dirt_provider`/`force_dirt`.
- `verify_jar.py --skip-links`: `errors=0 warnings=0`.
- Final JAR: `twilightdelight-3.2.10-mc26.4.jar` (`1757071` bytes, SHA-256 `BB11AA7AA4D672E65AF748FE59644E0588BC964D233F69852D0564F1385BD09A`).
