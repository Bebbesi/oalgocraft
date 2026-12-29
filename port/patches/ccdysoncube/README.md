# ccdysoncube (CC: Dyson Cube Program) — MC 26.4 Port Notes

- **Mod ID:** `ccdysoncube`
- **Version:** `1.2.0+26.4` (ported from `cc-dyson-cube-programm-1.2.0.jar`, MIT license)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Temurin JDK `25` (`major=69`, `--release 25`), native Vulkan (`0` OpenGL / `0` client-only refs)
- **Target Suite:** `CC-Suite-26.4.jar` (alongside `computercraft`, `advancedperipherals`, and `dysoncubeproject`)
- **Output Artifact:** `ccdysoncube-26.4.jar` (`37,754` B, `7` classes)
- **SHA-256:** `0ab185a84730d77bde7797981406c951f3bcb5ec520d2ebc2b70ddc32b4066e3`
- **MD5:** `4f8f0dfc4baf56d0ec409ad8f486297b`

## Upstream Check
No official MC `26.1`–`26.4` NeoForge release or GitHub source branch exists upstream (CurseForge `cc-dyson-cube-programm` latest is `1.2.0` for MC `1.21.1` NeoForge). Ported cleanly from the `1.2.0` JAR bytecode and resources with 100% registry, config, and Lua peripheral API parity.

## MC 26.4 / NeoForge 26.4.0.32-beta Changes
1. **`CCDysonCubeMod`:** Updated `@Mod` constructor to accept `(IEventBus, ModContainer)` directly; migrated config registration from removed `ModConfig.Type.COMMON` to NeoForge 26.4 `ModConfig.Type.LOCAL` (retaining filename `ccdysoncube-common.toml`); preserved `RegisterCapabilitiesEvent` `PeripheralCapability.get()` binding; added `BuildCreativeModeTabContentsEvent` entry in `CreativeModeTabs.REDSTONE_BLOCKS`.
2. **`CCDysonCubeConfig`:** Preserved `[dyson_data_connector].searchRadius` (default `5`, range `1..64`); switched accessor to primitive `CONNECTOR_SEARCH_RADIUS.getAsInt()`.
3. **`ModBlocks`:** Migrated to `DeferredRegister.createBlocks` / `DeferredRegister.createItems` (`registerBlock` + `registerSimpleBlockItem`) so MC 26.4 `BlockBehaviour.Properties.setId(...)`, `Item.Properties.setId(...)`, and `useBlockDescriptionPrefix()` are set automatically; migrated `SoundType.METAL` to `BlockSoundSets.METAL`.
4. **`ModBlockEntities`:** Replaced removed `BlockEntityType.Builder.of(...).build(null)` with MC 26.4 `new BlockEntityType<>(DysonDataConnectorBlockEntity::new, ModBlocks.DYSON_DATA_CONNECTOR.get())`.
5. **`DysonDataConnectorBlock`:** Removed MC 1.21 `CODEC`/`simpleCodec`/`codec()` overrides dropped from MC 26.4 `BaseEntityBlock`; retained `newBlockEntity` and `getRenderShape -> RenderShape.MODEL`.
6. **`DysonDataConnectorBlockEntity` & `Peripheral`:**
   - Migrated `saveAdditional(CompoundTag, HolderLookup.Provider)` / `loadAdditional(...)` to MC 26.4 `ValueOutput` / `ValueInput`.
   - Upgraded `detectSphereId()` to use a single `BlockPos.MutableBlockPos`, `level.isLoaded(cursor)` guard (zero forced chunk loads), and early squared-distance pruning while keeping identical nearest-component selection (`RayReceiverBlockEntity` / `EMRailEjectorBlockEntity`).
   - Updated `Peripheral.equals(IPeripheral)` to compare dimension (`level`) as well as `worldPosition`.
   - Preserved all 13 `@LuaFunction(mainThread = true)` methods verbatim (`getSphereId`, `setSphereId`, `clearSphereId`, `getSails`, `getBeams`, `getMaxSails`, `getMaxBeams`, `getProgress`, `getProgressFraction`, `getStoredPower`, `isGeneratingPower`, `getGenerationRate`, `getAllSphereIds`).
7. **Resources, Data & Metadata:**
   - Updated `META-INF/neoforge.mods.toml` dependencies (`neoforge [26.4.0.32-beta,26.5)`, `minecraft [26.4,26.5)`, `computercraft [1.116.2,)` `AFTER`, `dysoncubeproject [1.0.5,)` `AFTER`).
   - Updated `pack.mcmeta` to `min_format: 104`, `max_format: 129`.
   - Added required MC 26.4 client item model definition `assets/ccdysoncube/items/dyson_data_connector.json`.
   - Fixed recipe path (`data/ccdysoncube/recipes/` -> `data/ccdysoncube/recipe/dyson_data_connector.json`) and migrated shaped recipe keys to MC 26.4 string ingredient syntax with `"category": "redstone"`.
   - Updated `data/ccdysoncube/loot_table/blocks/dyson_data_connector.json` to MC 26.4 `LootPool` schema (`"condition": {"type": "minecraft:survives_explosion"}`, `"rolls": 1`).
   - Added `data/minecraft/tags/block/mineable/pickaxe.json` containing `ccdysoncube:dyson_data_connector` so `requiresCorrectToolForDrops()` drops the block when mined with a pickaxe.

## Verification
- `javac --release 25 -Xlint:all -Werror -parameters`: `0` errors, `0` warnings against MC `26.4` + NeoForge `26.4.0.32-beta` + `CC-Suite-26.4.jar` + `dysoncubeproject-26.4.jar` + `Titanium-Suite-26.4.jar`.
- `verify_patched_jar.py`: **PASS** (`max_major=69`, `dup_e=0`, `sigs=0`, `bad_jij=0`, `dup_members=0`, `GL=0/0/0/0/0`).
- `javap -v -p`: `7/7` classes PASS; `13/13` `@LuaFunction(mainThread = true)` verified; `0` client-only / GL / Blaze3D refs; `0` Mixins; `0` ATs.
- Temurin 25 `java -Xverify:all`: `7/7` classes linked and verified against MC `26.4` + NeoForge `26.4.0.32-beta` + `CC-Suite-26.4.jar` + `dysoncubeproject-26.4.jar` + `Titanium-Suite-26.4.jar`.
- Dry-run `merge_mod_jars.py --strict-collisions` (`CC-Suite-26.4.jar` + `dysoncubeproject-26.4.jar` + `ccdysoncube-26.4.jar`): **PASS** (`4` mods, `1,203` classes, `0` split packages, `0` resource collisions, `0` warnings, `1` merged tag JSON; fused JAR PASS on `verify_patched_jar.py`).
