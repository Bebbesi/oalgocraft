# Enderscape — Minecraft 26.4 Port to NeoForge (Code & Data Only)

- **Upstream repository:** `https://github.com/Penumbra-MC/Enderscape`
- **Base commit:** `6d1f0cb7b9dd08145c237858d0bfb51d50554bef` (already targeting MC `26.4` on Fabric)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, `net.neoforged.moddev` `2.0.150`, Java `25`, native Vulkan renderer
- **Artifact built locally:** `enderscape-neoforge-26.4-3.0.7.jar` (613 classes, max class major 69, 5,932 entries, `check_jar.py` -> `OK`)
- **License note:** `LICENSE.md` licenses all non-asset files (code, data, build scripts) under MIT, while `./src/main/resources/assets/` remains All Rights Reserved. This PR contains **code and data changes only** (zero assets).
- **Runtime status:** **Not tested in game.**

## Required & Optional Dependencies (Official NeoForge 26.4)
- `lithostitched` `>= 2.0.0` (built against official Modrinth `2.0.9-neoforge-26.4` — **not currently in the pack; must be added**)
- `yet_another_config_lib_v3` `>= 3.9.5` (built against official Modrinth `3.9.12+26.4-neoforge` — **not currently in the pack; must be added**)
- `JEI-Suite-26.4.jar` (optional compile-time)

## Summary of Changes (Fabric 26.4 -> NeoForge 26.4)
- **Build & metadata:** Replaced Fabric Loom with `net.neoforged.moddev` `2.0.150` targeting Java 25 / NeoForge `26.4.0.32-beta`, merging `src/main/java` and `src/client/java` (excluding `**/datagen/**` and `**/plugins/rrv/**`), resources `src/main/resources`, `src/client/resources`, `src/main/generated` (excluding `fabric.mod.json`, `enderscape.accesswidener`, `.cache/**`). Added `META-INF/neoforge.mods.toml` (`minecraft [26.4,26.5)`, `neoforge [26.4,)`, `loaderVersion [1,)`).
- **Access Widener -> AT:** Converted the 32-line `enderscape.accesswidener` (`classTweaker v1 official`) to `META-INF/accesstransformer.cfg`, plus 5 AT entries required without Fabric wideners (`PoiTypes.register`, `Blocks.litBlockEmission`, `Blocks.leavesProperties`, `Blocks.flowerPotProperties`, `RenderPipelines.precompiled`).
- **Entrypoint & client wiring:** Added `EnderscapeNeoForge` (`@Mod("enderscape")`) registering attachments, entity data serializers, biome modifier serializer, datapack registries (`NewDatapackRegistryEvent`), entity attributes (`EntityAttributeCreationEvent`), spawn placements (`RegisterSpawnPlacementsEvent`), vanilla block-entity block additions (`BlockEntityTypeAddBlocksEvent`), payloads (`RegisterPayloadHandlersEvent`), creative tab modifications (`BuildCreativeModeTabContentsEvent`), default item components (`ModifyDefaultComponentsEvent`), built-in packs (`AddPackFindersEvent`), commands, loot injection, damage/death/effect/dimension/axe-strip events, and `StructureMusicManager` tick/unload/logout/respawn listeners. Rewrote `EnderscapeClient` with `DependentDeferredRegister` for block-entity/entity renderers and particle providers, `EntityRenderersEvent.RegisterLayerDefinitions`, `RegisterColorHandlersEvent.BlockTintSources`, `RegisterHudLayersEvent`, `RegisterClientTooltipComponentFactoriesEvent`, `RegisterFluidModelsEvent`, `ItemTooltipEvent`, and `ClientTickEvent.Pre`.
- **Networking & attachments:** Migrated 11 clientbound and 2 serverbound payloads to `PayloadRegistrar` / `RegisterClientPayloadHandlersEvent`, `PacketDistributor.sendToPlayer`, and `ClientPacketDistributor.sendToServer`. Replaced all 23 Fabric attachment types with NeoForge `AttachmentType` (including the 5 previously omitted internal cooldown/idle/position attachments) and updated call sites from `getAttached`/`setAttached`/`removeAttached`/`hasAttached`/`getAttachedOrElse`/`modifyAttached` to NeoForge `getData`/`setData`/`removeData`/`hasData`/`getExistingData`.
- **Worldgen, blocks, fluid, config, JEI:** Replaced `EnderscapeBiomeModifications` with a NeoForge `BiomeModifier` (`data/enderscape/neoforge/biome_modifier/enderscape.json`), converting `WATER_FOG_COLOR` to `ARGB.vector3fFromRGB24(...)` and using `MobSpawnSettings.Builder.addSpawn`. Replaced `WoodTypeBuilder` with `WoodType`, `FabricFluid.travelLikeInLava` with standard lava drag/gravity movement math in `VoidLachrymaFluid`, `FabricLoader.getConfigDir()` with `FMLPaths.CONFIGDIR.get()`, stripped `ModMenuApi` from `EnderscapeModMenu` (preserving YACL screen builder), stripped `@Environment(EnvType.CLIENT)` across 95 files, and updated `EnderscapeJEI` / conversion managers to read `ServerLifecycleHooks.getCurrentServer()` / `recipeMap().byType(...)`.

## Known Limitations / Caveats
- **Not launched or tested in game.**
- `lithostitched` (`2.0.9-neoforge-26.4`) and `yet_another_config_lib_v3` (`3.9.12+26.4-neoforge`) are required runtime dependencies not yet present in the pack.
- **Fabric `TheEndBiomes` highland/midland/barrens injection** calls were removed (NeoForge has no built-in `TheEndBiomes` helper; terrain biome placement depends on Enderscape's `new_terrain` datapack / `lithostitched`).
- **Flammable block registrations** (`FlammableBlockRegistry`) were removed (NeoForge 26.4 does not have `FlammableBlockRegistry`; Enderscape woods/plants do not dynamically register burn/ignite odds until wired via block properties/mixin).
- **Dynamic registry aliases** (`DynamicRegistrySetupCallback`) were removed; built-in block/item/entity aliases are preserved.
- **`EnderscapeJEI`** queries `ServerLifecycleHooks.getCurrentServer()`, so recipe lists are populated in single-player / integrated server and empty on dedicated remote servers.
- **`MobSpawnSettings.Builder.addMobCharge`** for Rubblemite was removed (method unavailable on the 26.4 builder).
- **`VoidLachrymaFluid.onEntityFluidEnter` / `handleEntityTravelInFluid`** lost `@Override` (Fabric-specific fluid hooks; custom splash/lava travel methods are retained as plain methods and not automatically invoked by vanilla fluid physics).
- **`Fluid.Properties.itemEntityMovementMultiplier(0.98)`** was removed (Fabric-only property).