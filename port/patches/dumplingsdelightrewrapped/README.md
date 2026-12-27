# `DumplingsDelightRewrapped-neoforge-26.4-1.4.1` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `DumplingsDelightRewrapped-neoforge-26.4-1.4.1`
- **Version**: `26.4`
- **JAR**: `DumplingsDelightRewrapped-neoforge-26.4-1.4.1.jar` (`342860` B, SHA-256 `5ABCC862049250611CB0F41716AE4988F6ED5B9235E7B986A34927165BD5762B`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Dumpling's Delight Rewrapped (`dumplingsdelightrewrapped`) — NeoForge 26.4 Port

- **Upstream:** https://github.com/Joshcraft2002/Dumplings-Delight-Rewrapped
- **Base branch / commit:** `main` @ `c72f089b47a3cd4c4becd333859321aeb36c885b`
- **License (verified in repo `LICENSE`):** MIT License
- **Output jar:** `DumplingsDelightRewrapped-neoforge-26.4-1.4.1.jar` (341,202 bytes; 24 classes, max class major 69, 502 entries)
- **Verification:** `check_jar.py` -> `OK` (**not tested in game**).

## Dependencies
- `FarmersDelight-Suite-26.4.jar` (`farmersdelight [1.3.0,)`, wired via `-PpackModsDir=<path>` or `OALGO_MODS_DIR`).

## Summary of 26.4 Changes
1. **Build & metadata:** Upgraded to `net.neoforged.moddev` `2.0.150`, Gradle `9.9.4`, Java `25`, MC `26.4`, NeoForge `26.4.0.32-beta`. Updated `neoforge.mods.toml` (`minecraft [26.4,26.5)`, `neoforge [26.4,)`, `farmersdelight [1.3.0,)`, `loaderVersion [1,)`) and `DumplingsDelight.java` (`ModConfig.Type.COMMON` -> `SYNCED`).
2. **Access Transformer (`META-INF/accesstransformer.cfg`):** Removed `Villager.WANTED_ITEMS` (replaced by `DataComponents.VILLAGER_FOOD` via `.villagerFood(1)` on the 11 crop/seed items in `DumplingsDelightItems.java`); kept `StructureProcessorList.list`.
3. **Registries, Foods & Items (`DumplingsDelightBlocks`, `DumplingsDelightItems`, `DumplingsDelightFoodValues`, `GarlicItem`, `DumplingsDelightTags`):**
   - Added explicit `.setId(ResourceKey)` to all blocks and items; replaced `SoundType.WOOD` with `BlockSoundSets.WOOD`; replaced `ResourceLocation` with `Identifier`.
   - Moved `FoodProperties.Builder.effect(...)` effects into paired `Consumable` components (`ApplyStatusEffectsConsumeEffect`), replaced `MobEffects.JUMP` with `MobEffects.JUMP_BOOST`, added `.usingConvertsTo(...)` alongside `.craftRemainder(...)`, added `.villagerFood(1)` to all 11 crop/seed items previously added to `Villager.WANTED_ITEMS`.
   - Updated `GarlicItem`: `net.minecraft.advancements.triggers.CriteriaTriggers`, `DataComponents.FOOD`, `ItemStackTemplate` `getCraftingRemainder()`, `Prediction.SERVER_ONLY`, `appendHoverText` (`TooltipDisplay` + `Consumer<Component>`).
4. **Blocks (`DumplingMedleyBlock`, `EggplantBlock`):** Migrated `ItemInteractionResult` -> `InteractionResult`, `DirectionProperty` -> `EnumProperty<Direction>`, `level.isClientSide()`, `level.getRandom()`, `SoundEvents.WOOD.breakSound()`, `SoundEvents.GENERIC_EAT.value()`, `updateShape` 8-arg signature, `getAnalogOutputSignal` 4-arg signature.
5. **Worldgen & Loot (`VillageStructures`, `DumplingsDelightAddTableLootModifier`):** Migrated `registryAccess().lookupOrThrow(Registries.PROCESSOR_LIST)`, `Identifier.parse(...)`, `LootModifier` constructor (`Optional<Holder<LootItemCondition>>, int priority, ResourceKey<LootTable>`), `context.getResolver().get(this.lootTable)`.
6. **Villager Trades, Data & Assets:**
   - Replaced removed `VillagerTradesEvent` / `WandererTradesEvent` (`VillagerEvents.java`) with MC 26.4 data-driven JSONs: 14 `data/dumplings_delight/villager_trade/**/*.json` files and 3 `data/minecraft/tags/villager_trade/**/*.json` tag files.
   - Migrated 26 `loot_table` JSONs, 11 `loot_modifiers` JSONs (`conditions` -> `condition`), and 43 `recipe` JSONs (including FD `cutting` schema).
   - Generated 46 client item definitions in `assets/dumplings_delight/items/*.json`.

## Known Limitations / Untested
- Data-driven villager trades are always active (MC 26.4 removed the runtime event hook used by `ENABLE_FARMERS_DUMPLINGS_DELIGHT_TRADES` / `ENABLE_WANDERING_TRADER_DUMPLINGS_DELIGHT_TRADES`).
- **Not tested in game** — compile and `check_jar.py` only.

## Round 5 Build & Audit Verification
- **Staged JAR:** `out/jars_r5/DumplingsDelightRewrapped-neoforge-26.4-1.4.1.jar` (`342003` B, `24` classes, `max_major=69`, SHA-256 `679d9a7d80a0dda29f0427613403651e8a5116feb3a89d663a47d81cb3e3adb0`)
- **Static checks:** `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` GL/GLFW/`GlStateManager`, `bad_png=0, non_mod4_atlas=0, oob_uv=0, bad_json=0, plural_tags=0, bad_recipe_unlocked=0, missing_item_defs=0, missing_en_us=0` (`en_us` keys: `62`).
- **Round 5 fixes applied:** Added pack.mcmeta (104/129); added 5 missing seed en_us.json keys.
- **Live QA fix (`#1270`):** Chained `.mapColor(MapColor.PLANT)` on all 7 crops (`CHINESE_CABBAGES`, `GARLIC`, `GREENONION`, `CELERY`, `EGGPLANT`, `GARLIC_CHIVE`, `FENNEL`) (`ofFullCopy(Blocks.WHEAT)` safety in MC 26.4; compiled on `qa-host-a` with JDK 25 `--release 25`). Updated JAR: `342876` B, `24` classes, `max_major=69`, SHA-256 `53bfdd3c963aba0baf48ad1d0ac91641fc19c4318a61d072e2d6fc8cebe14b7d`.
