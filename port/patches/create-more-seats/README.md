# create-more-seats (`cms`) — MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 Port

- **Mod ID**: `cms`
- **Output JAR**: `out/jars/cms-1.2.0-mc26.4.jar` (611,894 B, 16 classes, max bytecode major `69`)
- **SHA-256**: `0209C7EE0845FE89879C1105603538D3934B290ADDEB771DD8E16DFF7C758521`
- **Target Stack**: Minecraft 26.4, NeoForge 26.4.0.32-beta, Create 6.0.11 (`Create-Suite-26.4.jar`), Java 25 (`--release 25`), Vulkan.

## Summary of Changes
1. **Block & Seat APIs (MC 26.4 / Create 6.0.11)**:
   - `DirectionalSeatBlock`: `EnumProperty<Direction>`.
   - `ModernSeatBlockBase`: `DataComponents.DYE`, `InteractionResult.TRY_WITH_EMPTY_HAND`, migrated `updateEntityMovementAfterFallOn` -> `bounceOn(Level, BlockState, BlockPos, Entity, double)`.
   - `FlatModernSeatBlock` / `FloorModernSeatBlock`: 8-arg `updateShape`.
   - `CMSBuilderTransformer`: `BlockSoundSets.METAL`, removed legacy `.addLayer`.
2. **Entity & Rendering**:
   - `ModernSeatEntity`: removed 2-arg ctor, migrated `Render` to `EntityRenderState` and 6-arg `shouldRender(..., float partialTick)`.
   - `CMSEntities`: `clientTrackingRange`/`updateInterval`.
   - `MainNeoForgeClient`: removed `bus = Bus.MOD`.
3. **Data & JSON Normalization**:
   - Stripped UTF-8 BOMs from 51 JSON files across `assets/` and `data/`.
   - Flattened legacy `{"item": ...}` / `{"tag": ...}` recipe objects in 32 recipe JSONs to MC 26.4 flat strings.
   - Passed upgraded `verify_jar.py` (`16 classes, max_major=69, errors=0, warnings=0, check_jar_links.py rc=0: 16 changed classes, 0 new problems`).
