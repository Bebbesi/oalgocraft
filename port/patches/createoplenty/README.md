# createoplenty — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `CreateOPlenty-NeoForge-Create+6.0.7-3.0.jar`
- **Output JAR**: `createoplenty-3.0-mc26.4.jar`
- **SHA-256**: `ef2eab8b0e34f507895ca40969a14e386573cb5f416e7153905ebf64fd9369e2`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Excluded 9 unused datagen-only classes (all generated resources already shipped in jar).
- Migrated `COPItems` to `DeferredRegister.Items.registerItem(..., SandPaperItem::new)` (`Item.Properties.setId`) and `COPBlocks` to `DeferredRegister.Blocks`.
- Converted all 30 recipes to MC 26.4 flat string schema; fixed 0 JSON files and 3 `recipe_unlocked` advancements.
- Generated 3 MC 26.4 item definitions under `assets/createoplenty/items/*.json`.
- Confirmed `biomesoplenty` (`GlitchCore-Suite-26.4.jar`) and `create` (`Create-Suite-26.4.jar`) are present. Compiled with `--release 25`.
