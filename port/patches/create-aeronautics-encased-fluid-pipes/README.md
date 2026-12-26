# create-aeronautics-encased-fluid-pipes (`aeroencasedpipe` 1.0.8) — MC 26.4 Port

- Target: MC 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 / Sable 2.0.7 / Create-Aeronautics 1.3.2 / Java 25 (`--release 25`, class major 69) / Vulkan
- JAR: `out/jars/aeroencasedpipe-1.0.8.jar` (8 classes, `max_major=69`, `errors=0, warnings=0, 0 new link problems`)

## Key Changes
- Removed duplicate upstream compile-stub `dev/eriksonn/aeronautics/content/blocks/hot_air/envelope/Envelope.java` to avoid JPMS split-package conflict with `aeronautics-neoforge-26.4-1.3.2.jar`.
- Relocated `ResourceLocation` -> `Identifier` and Ponder/Catnip packages to `net.createmod.ponder.api.client.*` / `net.createmod.catnip.api.*`.
- `AddonBlocks`: migrated `SoundType` -> `BlockSoundSets.WOOL`, `DyeColor#getMapColor` -> explicit `MapColor` switch, `DeferredRegister.createBlocks/createItems` with `.setId(ResourceKey)` + `useBlockDescriptionPrefix()`.
- `AddonBlockEntityTypes`: replaced `BlockEntityType.Builder.of(...)` with `new BlockEntityType<>(factory, false, blocks)`.
- `EnvelopeEncasedPipeBlock`: `ItemInteractionResult` -> `InteractionResult` (`SUCCESS`/`TRY_WITH_EMPTY_HAND`), `DyeItem#getDyeColor` -> `itemStack.get(DataComponents.DYE)`, `level.random` -> `level.getRandom()`, `placeItemBackInInventory` -> `add` + `drop(..., Prediction.SERVER_ONLY)`, `fallOn(..., double)`, `updateEntityAfterFallOn` -> `bounceOn(...)`.
- `EnvelopeEncasedPipeScenes`: `CreateFluidTank.fill(stack, false)`, `Items.BLUE_DYE` -> `Items.DYE.blue()`.
- Stripped UTF-8 BOM from 32 JSON files (16 blockstates + 16 block models) caught by `verify_jar.py`.
- Normalized `META-INF/neoforge.mods.toml`, `pack.mcmeta` (`[104,0]..[129,0]`), and generated `assets/aeroencasedpipe/items/*.json`.
