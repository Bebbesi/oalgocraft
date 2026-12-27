# `coffee_delight-1.4.1-mc26.4` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `coffee_delight-1.4.1-mc26.4`
- **Version**: `26.4`
- **JAR**: `coffee_delight-1.4.1-mc26.4.jar` (`165567` B, SHA-256 `86FE95C73C7DBECEDB821B06CA2786CC0E2074F88E5342742154C423CA8BC56B`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Coffee Delight (`coffee_delight`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Output JAR**: `out/jars_r4/coffee_delight-1.4.1-mc26.4.jar` (`165,522` B, `20` classes, `--release 25`, bytecode major `69`, SHA-256 `9FBCE80CDECDA814C9F82F3D9BBCC7F4E8E3A6E010A4FD3EA1800D8D6A068188`)
- **Upstream source**: exact 1.21.1 NeoForge `coffee_delight-1.4.1.jar` (Modrinth `jn1HiMrY`)
- **Suite target**: `FarmersDelight-Suite-26.4.jar`
- **Verify**: `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` OpenGL/GLFW/`GlStateManager`, `0` non-mod4 PNGs, `0` OOB UVs.

## Key Changes
1. **Metadata & Data Packs**: Updated `neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`), `pack.mcmeta` (`104`/`129`), added `META-INF/MANIFEST.MF`, renamed `worldgen/configured_feature/` -> `worldgen/feature/`, updated `BlockState` JSON (`Name`/`Properties` -> `id`/`properties`), migrated 20 `minecraft:recipe_unlocked` advancements (`recipe` -> `recipes` array), flattened recipes, generated missing `assets/coffee_delight/items/*.json`.
2. **MC 26.4 APIs**:
   - `ResourceLocation` -> `Identifier`, `DirectionProperty` -> `EnumProperty<Direction>`, `ItemInteractionResult` -> `InteractionResult`, `SoundType` -> `BlockSoundSets`, `UseAnim` -> `ItemUseAnimation`, `MobEffects.{MOVEMENT_SPEED,DIG_SPEED}` -> `{SPEED,HASTE}`.
   - Explicit `.setId(ResourceKey)` on all blocks and items in `BlockRegistry`, `ItemRegistry`, `BlockCoffeeBush`, `BlockCap`, `BlockCoffee`, `ItemClever`, `ItemCoffeeBase`.
   - `BlockEntityType` constructor replacing removed `BlockEntityType.Builder`.
   - `CoffeePotEntity`: migrated `loadAdditional(ValueInput)`, `saveAdditional(ValueOutput)`, `getUpdateTag(HolderGetter.Provider)` (also fixed upstream bug saving/loading `isFail` into `isFinish`).
   - `ItemClever`: migrated `getCraftingRemainder(ItemInstance)` returning `ItemStackTemplate`.
   - `ItemCoffeeBase`: migrated `Consumables.defaultDrink()`, 5-arg `appendHoverText(..., TooltipDisplay, Consumer<Component>, TooltipFlag)`, and added lazy `Supplier<Item>` constructor so `ItemRegistry` (`lambda$static$22`/`lambda$static$23`) no longer calls `new ItemStack(COFFEE_CAP.get())` / `new ItemStack(COFFEE_MAG.get())` during `minecraft:item` `RegisterEvent` (compiled remotely on `qa-host-a` with `C:\jdk-25\bin\javac.exe --release 25`).
   - Removed unused datagen-only `worldgen/` bootstrap classes (`ModFeatures`, `ModPlacement`, `ModBiomeModifier`).
   - `level.random` -> `level.getRandom()`, `level.isClientSide` -> `level.isClientSide()`.
