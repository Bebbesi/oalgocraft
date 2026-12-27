# create-solar-powered (`createsolar`) — MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 Port

- **Mod ID**: `createsolar`
- **Output JAR**: `out/jars/createsolar-1.2.2-mc26.4.jar` (17 classes, max bytecode major `69`)
- **SHA-256**: `470230294ED388E07DE04A67B9C30A82A9C0D4A621C45ABC1E071348A1D4464E`
- **Target Stack**: Minecraft 26.4, NeoForge 26.4.0.32-beta, Create 6.0.11 (`Create-Suite-26.4.jar`), Java 25 (`--release 25`), Vulkan.

## Summary of Changes
1. **Energy / Transfer API (`SolarPanelBlockEntity`, `CreateSolar`)**:
   - Rewrote `SolarPanelBlockEntity` for NeoForge 26.4 `EnergyHandler` + `Capabilities.Energy.BLOCK` + `SnapshotJournal` + `Transaction.openRoot()`.
   - Migrated serialization to `ValueInput`/`ValueOutput` and `getUpdateTag(HolderGetter.Provider)`.
   - Used `level.getMaxY()` and `Math.clamp`.
2. **Block / Registration APIs**:
   - `ModBlockEntities`: `new BlockEntityType<>(...)`.
   - `ModBlocks`: `BlockSoundSets.METAL`.
   - `SolarPanelBlock`: removed `codec()`, updated `getAnalogOutputSignal(..., Direction)`.
   - `CreateSolar`: `Capabilities.Energy.BLOCK`, `event.getTabKey().identifier()`, `net.createmod.ponder.api.client.PonderIndex`.
3. **Ponder & Vulkan HUD (`ClientIntegration`, `ponder/`)**:
   - Remapped Ponder imports to `net.createmod.ponder.api.client.{registration,scene}.*`.
   - Migrated `ClientIntegration` from `RenderGuiEvent.Post` to `RenderHudEvent.Post` with `GuiGraphicsExtractor.text(..., 0xFFFFFFFF, true)`, cached `GogglesItem.isWearing` `Method` once instead of per-frame reflection, and removed per-frame `String.format`.
4. **Data / JSON Normalization**:
   - Renamed `data/immersiveengineering/tags/blocks/` -> `data/immersiveengineering/tags/block/`.
   - Flattened `data/createsolar/recipe/solar_panel.json` keys to MC 26.4 flat string syntax.
   - Passed upgraded `verify_jar.py` (`17 classes, max_major=69, errors=0, warnings=0, check_jar_links.py rc=0: 17 changed classes, 0 new problems`).
