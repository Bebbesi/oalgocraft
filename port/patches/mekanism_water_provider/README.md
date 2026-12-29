# Mekanism Water Provider - MC 26.4 / NeoForge 26.4.0.32-beta Port Notes

- **Mod ID:** `mekanism_water_provider` (`Mekanism Water Provider`)
- **Version:** `1.1.0-mc26.4` (MIT License, upstream author `SaltWood_233`)
- **Upstream Check:** Modrinth (`mekanism-water-provider`) latest release targets MC `1.21.1` only (`v1.1.0`); no upstream `26.1`-`26.4` release or branch exists. Ported cleanly from the MIT `1.21.1-1.1.0` artifact against Mekanism `10.8.0`.
- **Target Runtime:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` (`FML 13`) / Temurin JDK `25` (`major=69`, `JAVA_25`) / Native Vulkan (`0` OpenGL refs)
- **Target Parent Suite:** `Mekanism-Suite-26.4.jar` (`mekanism 10.8.0`, `javafml`, shared client+server)
- **Artifact:** `mekanism_water_provider-26.4.jar` (`40,552` B | `14` classes | `SHA-256: 959099c5f4d063c72eda225be188d10aa1c82d315a6fc736fbc69883d3a87311` | `MD5: 2a73a0e7f90a8782b8a20f365a6b4579`)

## MC 1.21.1 -> MC 26.4 / Mekanism 10.8.0 Changes

1. **Core & Registration APIs:**
   - Migrated `ResourceLocation` -> `net.minecraft.resources.Identifier`, `net.minecraft.Util` -> `net.minecraft.util.Util`, and `FMLEnvironment.dist` -> `FMLEnvironment.getDist()`.
   - Updated `MWPBlocks` to `BlockDeferredRegister.registerMekItem` with `BlockTileModel(type, properties.mapColor(MapColor.COLOR_CYAN))` and Mekanism 10.8.0 `mekanism.common.component.containers.*` (`ContainerType`, `FluidTanksBuilder`, `ItemSlotsBuilder`).
   - Updated `MWPShapes.WATER_PROVIDER` from `VoxelShape[]` to single `VoxelShape` matching `BlockTypeBuilder.withCustomShape(VoxelShape)`.
   - Updated `MWPCreativeTabs` to `CreativeTabDeferredRegister.addToDisplay(MWPBlocks.BLOCKS, params, output)` and `Identifier`-based `withTabsBefore(...)`.
   - Updated `MWPGeneralConfig.getConfigType()` from removed `ModConfig.Type.SERVER` to `ModConfig.Type.SYNCED`; used `.getOrDefault()` for safe early reads.
2. **Mekanism 10.8.0 Transfer API & Data-Driven Upgrades (`TileEntityWaterProvider`):**
   - Migrated container holders to `MekContainerHelper.forSideWithFluidConfig(this)` and `MekContainerHelper.forSide(this.facingSupplier)`.
   - Updated `BasicInventorySlot.at(...)` to `ItemResource` predicates and `Slot.Section.INPUT`, and `VariableCapacityFluidTank.output(...)` to `LongSupplier`.
   - Migrated side configuration to `configComponent.setupOutputConfig(TransmissionType.FLUID, this.fluidTank).setDataType(DataType.OUTPUT, RelativeSide.FRONT)` and reused `TileEntityConfigurableMachine`'s final `ejectorComponent`.
   - Replaced removed `FluidUtil.getFluidContained` with `BucketItem.getContent()` fast-path + NeoForge 26.4 Transfer API `net.neoforged.neoforge.transfer.fluid.FluidUtil.getFirstStackContained(...)`.
   - Updated `onUpdateServer(ServerLevel)` and capacity clamping to execute tank mutations inside `Transaction.openRoot()` / `tx.commit()`.
   - Migrated upgrades from enum `Upgrade` to Mekanism 10.8.0 data-driven `Holder<Upgrade>` / `UpgradeIds.SPEED` / `UpgradeIds.FILTER` / `TagKey<Upgrade>` (`water_provider_speed_only` and `water_provider_with_filter` upgrade-support tags) preserving dynamic `allowFilterUpgrade` gating, exponential speed scaling, and `getUpgradeWindowInfo(...)`.
3. **Client GUI & Vulkan Screen Registration:**
   - Replaced removed `ClientRegistrationUtil.registerScreen` with `MenuScreenDeferredRegister` in `ClientSetup`.
   - Updated `GuiWaterProvider` to `GuiGraphicsExtractor` (`drawForegroundText(GuiGraphicsExtractor)`), `FluidResource` / `amountAsLong()`, and 0-arg `this.tile::getFluidTanks`.
4. **Resources, Data & Fusion Hygiene:**
   - Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `mekanism [10.8,)`), `pack.mcmeta` (`min_format: 104`, `max_format: 129`), and relocated logo to `assets/mekanism_water_provider/logo.png` (zero collision during suite fusion).
   - Added MC 26.4 item model definition `assets/mekanism_water_provider/items/water_provider.json`.
   - Updated `data/mekanism_water_provider/recipe/water_provider.json` to MC 26.4 string ingredient format (`minecraft:redstone`, `#c:ingots/osmium`, `#c:ingots/steel`, `minecraft:bucket`).
   - Migrated `data/mekanism_water_provider/loot_table/blocks/water_provider.json` to MC 26.4 `LootPool.CODEC` (`"rolls": 1`, `"condition": {"type": "minecraft:survives_explosion"}`, `"modifier": [{"type": "minecraft:copy_name", ...}, {"type": "minecraft:copy_components", ...}]` including `mekanism:ejector` and `mekanism:side_config`).
   - Added Mekanism 10.8.0 upgrade support tags under `data/mekanism_water_provider/tags/mekanism/upgrade/upgrade_support/`.

## Verification

- `verify_patched_jar.py`: **PASS** (`40,552` B, `14` classes, `max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`).
- `javap -v -p`: **14/14 PASS** (`0` errors; `0` client-only class references in non-`client/` classes).
- Temurin 25 `-Xverify:all -XX:AOTMode=off` classlink against live `Mekanism-Suite-26.4.jar` + MC `26.4` + NeoForge `26.4.0.32-beta`: **14/14 OK (`fail=0`)**.
- Dry-run `merge_mod_jars.py --strict-collisions` atop `Mekanism-Suite-26.4.jar`: **PASS** (`0` split packages, `0` resource collisions, `0` warnings; fused test JAR passed `verify_patched_jar.py`).
