# draconic-evolution

- **Upstream**: https://github.com/Draconic-Inc/Draconic-Evolution
- **Branch/Base**: `1.21` (commit `6251e32 Merge pull request #2011 from FoxMcloud5655/misc-fixes`)
- **License**: `LicenseRef-CoFH-Dont-Be-a-Jerk-License` (all rights reserved; mod packs may redistribute it and derived code must stay public, so this repo keeps the patch, never the jar)
- **Status**: `IN PROGRESS` (does not compile yet)

## Progress
- javac error lines: **8730 → 4124**. About half of what is left is in `client/render`.
- Patch: `changes.patch.txt` (unified diff against `6251e32`, 239 files).

## Done
- Build on ModDevGradle `2.0.150`, NeoForge `26.4.0.32-beta`, Java 25, CodeChickenLib `4.6.1.1` and BrandonsCore `3.2.1.9999` from Maven local.
- Mechanical API renames: `ResourceLocation` → `Identifier`, `isClientSide()`, `getRandom()`, `ChunkPos` accessors, NBT getters that now return `Optional`, `InteractionResult` (no more holder classes), the new `appendHoverText` signature, and imports of the classes 26.4 moved to other packages.
- `DEContent`: blocks, items and entities get their registry id in their properties (required since 26.x). `BlockEntityType` uses its constructor. Block sounds use `BlockSoundSets`.
- World generation: `ChaosIslandFeature` and `EnderCometFeature` implement the new `Feature` interface with a `MapCodec`, registered in `FEATURE_TYPE`.
- Modular tools and the chestpiece extend `Item` and use `Item.Properties#pickaxe/axe/shovel/hoe/sword/tool/humanoidArmor`. `DETier` builds a `ToolMaterial` record.

## Left out on purpose (for now)
- `integration/computers`: CC: Tweaked has no 26.4 build.
- `datagen`: the 1.21.1 data generators are excluded from the build. The jar ships `src/main/generated`, which still has to be converted to the 26.4 formats (item model definitions, recipes, worldgen).

## To do
- Remaining errors in tile entities, Guardian entities, menus and inventories (`IItemHandler` → the 26.4 transfer API), modules and GUIs.
- Rendering: every renderer has to move to the 26.4 render-state and `SubmitNodeCollector` model. The 11 files that still import `GlStateManager` are marked `PORT-26.4: OpenGL only`.
- **Reactor sun / energy core / crystals**: these use DE's own shaders (`shaders/core/reactor*.{vsh,fsh}`, `energy_core`, `energy_crystal`...). The CodeChickenLib port makes shader compilation and uniform uploads no-ops, so these effects draw nothing. They have to be rebuilt as 26.4 `RenderPipeline`s.
- Server logic (reactor, energy core, fusion crafting) must not be stubbed to make it compile.
