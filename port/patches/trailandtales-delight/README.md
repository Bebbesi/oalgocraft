# Trail&Tales Delight (`trailandtales-delight`) — NeoForge 26.4 Port

- **Upstream:** https://github.com/Vzling/Trail-And-Tales-Delight
- **Base branch / commit:** `1.21.1-neoforge` @ `72cbd97fd2c51df02efdd0f2dfa7378e01887789`
- **License (verified in repo `LICENSE`):** MIT License
- **Output jar:** `trailandtales_delight-neoforge-26.4-0.1.jar` (165,908 bytes; 23 classes, max class major 69, 307 entries)
- **Verification:** `check_jar.py` -> `OK` (**not tested in game**).

## Dependencies
- `FarmersDelight-Suite-26.4.jar` (`farmersdelight [1.3.0,)`, wired via `-PpackModsDir=<path>` or `OALGO_MODS_DIR`).

## Summary of 26.4 Changes
1. **Build & metadata:** Upgraded to `net.neoforged.moddev` `2.0.150`, Gradle `9.9.4`, Java `25`, MC `26.4`, NeoForge `26.4.0.32-beta`. Updated `neoforge.mods.toml` ranges to `minecraft [26.4,26.5)`, `neoforge [26.4,)`, `farmersdelight [1.3.0,)`, `loaderVersion [1,)`. Updated `trailandtales_delight.mixins.json` to `JAVA_25`. Cleaned comment from `accesstransformer.cfg`.
2. **Event bus & registries:** Removed `bus = EventBusSubscriber.Bus.MOD` from `@EventBusSubscriber`. Added explicit `.setId(ResourceKey)` to all blocks (`ModBlock.java`) and items (`ModItem.java`), replaced `SoundType` with `BlockSoundSets` (`DECORATED_POT`, `MUD`, `WOOD`), replaced `ItemNameBlockItem` with `BlockItem`.
3. **Foods & consumables (`TATDFoodValues.java`, `ModItem.java`, `TATDConsumableItem.java`):** Moved removed `FoodProperties.Builder.effect(...)` calls into paired `Consumable` components (`ApplyStatusEffectsConsumeEffect`), replaced `MobEffects.DAMAGE_RESISTANCE` with `MobEffects.RESISTANCE`, updated `usingConvertsTo(...)`, migrated `CriteriaTriggers` to `net.minecraft.advancements.triggers.CriteriaTriggers`, updated `getCraftingRemainder()` (`ItemStackTemplate`), `Player.drop(..., Prediction.SERVER_ONLY)`, `Configuration.ENABLE_FOOD_EFFECT_TOOLTIP`, and `appendHoverText` (`TooltipDisplay` + `Consumer<Component>`).
4. **Knives & items (`CherryIronKnife.java`, `SnifferEggshellKnife.java`, `PitcherPlant.java`):** Migrated `Tier`/`Tiers` to `ToolMaterial` + `applySwordProperties(...)` for `KnifeItem(Properties)` in Farmer's Delight `1.3.0`; updated `PitcherPlant.appendHoverText`.
5. **Blocks (`BuddingLanternFruitBlock`, `CheeseBlock`, `CookedSnifferEggBlock`, `StuffedSnifferEggBlock`, `CurdBlock`, `LanternFruitVineBlock`, `MudStoveBlock`):**
   - Migrated `ItemInteractionResult` -> `InteractionResult`, `DirectionProperty` -> `EnumProperty<Direction>`, `level.isClientSide` -> `level.isClientSide()`, `level.random` -> `level.getRandom()`, `updateShape` 8-arg signature, `getCloneItemStack` (`public`, 4-arg), `BonemealableBlock` (`BonemealSource` parameter), `ModTags.Items.KNIVES`, `ModTags.Blocks.ROPES`, `ModSounds.BLOCK_TOMATOES_PICK_TOMATOES`, `SoundEvents.HONEY_BLOCK` / `AMETHYST_BLOCK` sound collections, `SpellParticleOption.create(...)`, `playerDestroy(ServerLevel, ServerPlayer, ...)`, `Identifier.parse(...)`.
   - Moved `CurdBlock.appendHoverText` tooltip onto its `BlockItem` in `ModItem.CURD_BLOCK` (block tooltips removed in MC 26.4).
   - **Note:** `LanternFruitVineBlock.isLadder` no longer overrides a NeoForge hook (climbability is driven by the `minecraft:climbable` block tag in MC/NeoForge 26.4).
6. **Mixins (`CookingPotMenuMixin.java`):** Removed unused `RecipeWrapper` import, dropped removed `RecipeBookMenu` type parameters, called `AbstractContainerMenu.stillValid(...)`.
7. **Data & assets:** Migrated all 5 `loot_table` JSONs and all 6 `recipe` JSONs (including 1.20.1 `result.item` -> `result.id`, `cutting` `result.item` object shape, `forge:tools/knives` -> `neoforge:compound` `farmersdelight:item_ability` `knife_dig` + `#c:tools/knife`), fixed a trailing comma in `data/minecraft/tags/blocks/mineable/axe.json`, and generated 38 client item definitions in `assets/trailandtales_delight/items/*.json`.

## Known Limitations / Untested
- `LanternFruitVineBlock` climbability relies on `minecraft:climbable` block tag rather than `IBlockExtension.isLadder` (no runtime verification).
- `data/minecraft/tags/blocks/...` folder name kept as-is from upstream (note: MC 1.21+ uses singular `tags/block/`).
- **Not tested in game** — compile and `check_jar.py` only.
