# create-prismatic-shine (`createprism`) — MC 26.4 Port

- **Source**: `sources/create-prismatic-shine/decompiled/` + `jars/createprism-1.2.2.jar`
- **Target**: MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` (`Create-Suite-26.4.jar`) / Java 25 (`--release 25`, bytecode major 69) / Vulkan
- **Output JAR**: `out/jars/createprism-1.2.2-mc26.4.jar` (1,291,008 B)
- **SHA-256**: `A4E2001A25A96D6084EF308F21552A466F805778090022AE10B1B110D37EE285`
- **Verification**: `verify_jar.py` PASS (`24 classes, max_major=69, errors=0, warnings=0, check_jar_links.py rc=0: 24 changed classes, 0 new problems`)

## Key Changes
- Removed dead/unregistered `AllArmInteractionPointTypesMixin.java`, unused `createprism.mixins.json` (with stale refmap), bogus `FishingHook` `accesstransformer.cfg`, and `block/package-info.java`.
- Updated `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`) and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`).
- Migrated imports: `ResourceLocation` -> `Identifier`, `catnip.lang.FontHelper` -> `catnip.api.client.lang.FontHelper`, `catnip.data.Couple` -> `catnip.api.data.Couple`, `ponder.api.registration.*` -> `ponder.api.client.registration.*`, `ponder.foundation.PonderIndex` -> `ponder.api.client.PonderIndex`, `world.level.BlockAndTintGetter` -> `client.renderer.block.BlockAndTintGetter`, `SoundType` -> `BlockSoundSets`.
- Updated `GlassBlockBuilders`: fixed `isViewBlocking` to 4-arg `StateArgumentPredicate<AABB>`; stripped datagen-only `.blockstate/.recipe/.loot/.model` calls (resources already bundled).
- Updated `CPBlockEntities` to use `CreatePrism.REGISTRATE.blockEntity(...).validBlocksDeferred(...).visual(...).renderer(...).register()` (replaces removed `BlockEntityType.Builder` and `BlockEntityRenderers.register`).
- Updated `CPBlocks` raw `GlassBlockList` instantiations with diamond `<>`.
- Updated `CPClient`: removed removed `bus = Bus.MOD` and `ItemBlockRenderTypes` calls (MC 26.4 detects translucency via `ChunkSectionLayer.byTransparency`).
- Generated 45 `assets/createprism/items/*.json` item definitions and flattened 20 `item_application`/`stonecutting` recipes to MC 26.4 flat string syntax.
