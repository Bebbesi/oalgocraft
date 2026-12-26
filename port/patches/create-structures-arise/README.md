# create-structures-arise — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `Create-Structures-Arise-1.21.1-NeoForge-176.49.49.jar`
- **Output JAR**: `create_structures_arise-176.49.49-mc26.4.jar`
- **SHA-256**: `d03d66d93e4b411ba7b6d057cabe6f1b6e2dbf86f32aa9a2a585e7c2b77f96c9`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Updated `ChunkGeneratorStructureStateMixin` `<init>` signature for MC 26.4 (added `ChunkPos spawnChunk` param).
- Retargeted `StructurePlacementAccessor` to `AbstractSpreadingStructurePlacement` and updated `DynamicRandomSpreadStructurePlacement`.
- Updated `StructureDebugMixin` to use `VerticalAnchor.Context.from(...)`, `lookupOrThrow`, and `(Structure)(Object)this`.
- Migrated `CreateStructuresAriseConfigScreen` to `GuiGraphicsExtractor` (`extractBackground`/`extractRenderState`/`centeredText`/`text`, `minecraft.gui.setScreen`) with explicit `0xFF` alpha colors.
- Migrated `CreateAriseCommands` (`Permissions.COMMANDS_GAMEMASTER`), `BrassAgeCompatibility` (`getValue`), and `CreateStructuresAriseServerConfig` (`ModConfig.Type.LOCAL`).
- Updated `mixins.create_structures_arise.json` to `JAVA_25`; NBT patcher renamed 234 `minecraft:generic.*` attrs; fixed 0 JSON, 0 advancements.
