# shield-generators (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 / Vulkan)

- **JAR:** `out\jars\shield_generators-1.4.0-mc26.4.jar` (`141,682` bytes, `44` classes, `max_major=69`)
- **SHA-256:** `49C8CAECE25FCFB3CED2549BBB2B2648B97A52D5860DDCAC064BDE735C0C11F7`
- **Dependencies:** `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `sable` (`sable-neoforge-26.4-2.0.7.jar` + JiJ `sable-companion-common-26.4-1.6.0.jar`)
- **Verify:** `verify_jar.py` `[PASS] errors=0, warnings=0, max_major=69` (only expected 7 `dev/ryanhcode/sable/*` link lines because `sable` is in `out\jars\`, not `C:\oalgo_v3_test\game\mods\`)

## Key Changes
1. **Registration & Config (`ExampleMod.java`, `ExampleModClient.java`):**
   - Migrated to `DeferredRegister.Blocks`/`Items`, `BlockSoundSets.METAL`, `ModConfig.Type.LOCAL`, `Capabilities.{Item,Energy}.BLOCK`.
   - Split client registrations into `@Mod(dist = Dist.CLIENT) ExampleModClient` using `DependentDeferredRegister.BlockEntityRenderers` + `DependentDeferredRegister.MenuScreen`.
2. **Sable 26.4 & MC 26.4 API (`SableSupport.java`, `ShieldRegistry.java`, `ShieldGeneratorBlockEntity.java`):**
   - `new ChunkPos(pos)` -> `ChunkPos.containing(pos)`.
   - `level.random` -> `level.getRandom()`; `hasImpulse`/`hurtMarked` -> `needsSync = true`.
   - `saveAdditional`/`loadAdditional`/`getUpdateTag` migrated to `ValueOutput`/`ValueInput`/`TagValueOutput` (`HolderGetter.Provider`).
   - `InternalEnergyStorage` migrated to NeoForge 26.4 Transfer API (`SnapshotJournal<Integer>` + `EnergyHandler`); automation item handler uses `WorldlyContainerWrapper` (`ResourceHandler<ItemResource>`).
   - Verified `SubLevelContainer`, `BlockEntitySubLevelActor`, `ServerSubLevel`, and `LevelPlot` against live `sable-neoforge-26.4-2.0.7.jar`.
3. **Blocks, Menus, Networking, Rendering (`ShieldGeneratorBlock.java`, `ShieldGeneratorMenu.java`, `ShieldGeneratorScreen.java`, `ShieldImpactPayload.java`, `ShieldGeneratorRenderer.java`):**
   - Pure Vulkan `BlockEntityRenderState` + `SubmitNodeCollector` renderer (zero OpenGL / GLFW / GlStateManager / custom `ShaderState`).
   - `GuiGraphicsExtractor` 1-arg `extractRenderState(GuiGraphicsExtractor)` using `guiGraphics.mouseX()`/`mouseY()`, `0xFF` alpha text colors, SDL3 `MouseButtonEvent.isLeftMouse()`.
   - `Slot.Section`, `Identifier`, `ChunkPos.containing`, `affectNeighborsAfterRemoval`, `InteractionResult`.
   - Resources updated (`pack.mcmeta`, `assets/shield_generators/items/shield_generator.json`, flattened `data/shield_generators/recipe/shield_generator.json`).
