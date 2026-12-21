# refined-storage-mekanism-integration (Refined Storage - Mekanism Integration)

- **Upstream**: https://github.com/refinedmods/refinedstorage-mekanism-integration
- **Branch/Base**: `main` (commit `154c924`, upstream `1.2.0` for MC 1.21.1)
- **License**: `MIT`
- **Status**: `BUILD_GREEN` (**0 errors**, `0/0/0/0/0` GL, `GL11=0`, `VerifyJars` `54 cls / 299 mth / fail=0`, isolated NF `26.4.0.32-beta` server boot `Done (0.816s)!`, 0 mod loading errors)
- **Artifact**: `_build/port-26-jars/refinedstorage-mekanism-integration-1.2.0-26.4.jar` (`162,662` B, sha256 `e7a822093cf29e632ad0def8bb3661a2f38bf2ba729e0b711be1b8b56836e9ec`)
- **Patch**: `changes.patch.txt` (`157,253` B, `3,256` lines, UTF-8 no BOM, LF, `CR=0`, `NUL=0`, relative `a/`/`b/` paths)

## Summary of MC 26.4 / NF 26.4 Port
- Switched Gradle build from `com.refinedmods.refinedarchitect` to standalone ModDevGradle `2.0.150` targeting NeoForge `26.4.0.32-beta`, Gradle `9.4.0`, and JDK 25, compiling against local `libs/refinedstorage-neoforge-3.2.1-26.4.jar`, `libs/Mekanism-Suite-26.4.jar`, and `libs/jei-26.4-neoforge-32.4.0.8.jar`.
- Migrated `ChemicalResource` to wrap data-driven `Holder<Chemical>` (`ChemicalInstance.CHEMICAL_HOLDER_CODEC`/`STREAM_CODEC`) and `ResourceStorageType` for Mekanism `10.8.0` + Refined Storage `3.2.1`.
- Migrated all chemical storage/transfer adapters (`ChemicalCapabilityCache`, `ChemicalExtractableStorage`, `ChemicalInsertableStorage`, `ResourceContainerChemicalHandlerAdapter`, `ChemicalResourceFactory`, `ChemicalResourceContainerInsertStrategy`, `ChemicalGridExtractionStrategy`, `ChemicalGridInsertionStrategy`, `ChemicalGridInsertionHint`, `ChemicalGridResource`, `ChemicalStorageMonitorInsertionStrategy`, `ChemicalPatternProviderExternalPatternSink`) to NeoForge 26.4 Transfer API `ResourceHandler<mekanism.api.chemical.ChemicalResource>` + transactional `Transaction`/`SnapshotJournal`.
- Migrated `QioExternalStorageProvider` to Mekanism 10.8 `IQIOFrequency` Transfer API (`forAllStoredTypes`, `massInsert`/`massExtract` with `ItemResource` + `Transaction`).
- Replaced OpenGL/Tesselator/BufferUploader rendering in `ChemicalRenderer` with MC 26.4 `GuiGraphicsExtractor.blitSprite(GuiPipeline.TEXTURED, ...)` + `SubmitNodeCollector.submitCustomGeometry(..., RenderTypes.entitySolid(...))` using `AtlasIds.BLOCKS` (0 GL/LWJGL bytecode references).
- Updated RS 3.2.1 & NF 26.4 registrations: `GridResourceType`, `ClientRegistries.MENU_SCREEN` via `RegisterEvent`, `BlockProperties.stone(id)`, `Item.Properties.setId(...)`, `ModConfig.Type.LOCAL`, `FMLEnvironment.getDist()`, `@NullMarked`, `ResourceHandlerExternalPatternSinkStrategyFactoryImpl`, and removed unavailable EMI converter.
- Converted all 22 recipe JSONs to MC 26.4 ingredient string format and migrated the 6 chemical disk/block upgrade recipes to `refinedstorage:storage_container_upgrade`.
