# create-aeronautics-physics-gantry (MC 26.4 Port)

- **Mod ID**: `createaerophysicsgantry`
- **Version**: `1.2.1`
- **JAR**: `out/jars/createaerophysicsgantry-1.2.1.jar` (`234,552` bytes, `44` classes, `max_major=69`)
- **SHA-256**: `D1051B041474089DFDC1192A0FCDEC8189F525D4F08DDC4F4CFD03FA11A3DEC0`
- **Stack**: MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Sable `2.0.7` / Aeronautics `1.3.2` / Simulated `1.3.2` / optional `bits_n_bobs` `2.3.5` / Java `25` (`--release 25`) / Vulkan + SDL3

## Summary of Port Changes
1. **MC 26.4 / NeoForge 26.4 API updates**:
   - `ItemInteractionResult` -> `InteractionResult` (`TRY_WITH_EMPTY_HAND`, `SUCCESS`, `FAIL`, `SUCCESS_SERVER`).
   - `BlockBehaviour.onRemove` -> `affectNeighborsAfterRemoval(BlockState, ServerLevel, BlockPos, boolean)`.
   - `BlockBehaviour.updateShape` and `neighborChanged` updated to MC 26.4 signatures (`LevelReader`, `ScheduledTickAccess`, `RandomSource`, `Orientation`).
   - `Level.isClientSide` -> `Level.isClientSide()`.
   - `Direction.getNormal()` -> `Direction.getUnitVec3i()`.
   - `Direction.getNearest(dx, dy, dz)` -> `Direction.getApproximateNearest(...)` / 4-arg `Direction.getNearest(x, y, z, Direction.UP)`.
   - `BlockPos.getCenter()` -> `Vec3.atCenterOf(pos)`.
   - `RenderShape.ENTITYBLOCK_ANIMATED` -> `RenderShape.INVISIBLE` on `PhysicsGantryShaftBlock`.
   - `Inventory.placeItemBackInInventory(stack)` -> `placeItemBackInInventory(stack, Prediction.SERVER_ONLY)`.
   - `Player.displayClientMessage(..., true)` -> `Player.sendOverlayMessage(...)`.
   - `Minecraft.screen` -> `Minecraft.gui.screen()`.
   - `Mth.clamp(int/float, ...)` -> `Math.clamp(...)`.
   - `SoundEvents.WOOD_PLACE` / `WOOL_BREAK` -> `BuiltInRegistries.SOUND_EVENT.getValue(Identifier.withDefaultNamespace("block.wood.place" / "block.wool.break"))`.
   - `CompoundTag` optional getters + `UUIDUtil.CODEC` (`store`/`read`, `getLongOr`, `getIntOr`, `getDoubleOr`, `getFloatOr`, `getBooleanOr`, `getCompoundOrEmpty`).
   - `DustParticleOptions` updated to `Color.getRGB()` (`int`) instead of `Vector3f`.
2. **Create 6.0.11 / Ponder / Catnip / Registrate updates**:
   - `MultiBufferSource` -> `com.simibubi.create.foundation.render.MultiBufferSource`, `RenderType` -> `net.minecraft.client.renderer.rendertype.RenderType`, `RenderTypes.entitySolidBlockMipped()`.
   - `AnimationTickHolder.getRenderTime(level)` -> `AnimationTickHolder.getRenderTime()`.
   - `BeltWheelRenderer`: removed removed `shouldRenderOffScreen` override; replaced `LevelRenderer.getLightColor` with `LightCoordsUtil.pack(level.getBrightness(LightLayer.BLOCK, pos), level.getBrightness(LightLayer.SKY, pos))`; replaced `camera.getPosition()` check with `minecraft.player.position()`.
   - `PhysicsGantryCarriageRenderer`: switched to `CreateSuperByteBuffer` with `translate` + `rotate(Axis.*.rotationDegrees(...))`.
   - `PlacementHelpers.register(...)` now returns `IPlacementHelper` directly; `PlacementOffset.placeInWorld` -> `placeInLevel`.
   - Ponder imports updated to `net.createmod.ponder.api.client.element.*`.
   - Removed legacy 1.21.1 Registrate `.blockstate`/`.recipe`/`.model` datagen lambdas in `CAPGBlocks.java` and `event.getMods()` guard in `CAPGDatagen.java`.
3. **Resources (extracted from original `createaerophysicsgantry-1.2.1.jar` and normalized to MC 26.4)**:
   - Restored 31 generated resource files (3 blockstates, 12 shaft variant models, 3 item models, `en_us.json`/`en_ud.json`, 3 loot tables, 3 recipes, 3 recipe advancements, 2 mineable tags).
   - Added 3 required MC 26.4 item definitions (`assets/createaerophysicsgantry/items/{belt_wheel,physics_gantry_carriage,physics_gantry_shaft}.json`).
   - Flattened all 3 recipe ingredients to MC 26.4 string format.
   - Updated all 3 `minecraft:recipe_unlocked` advancements from `"recipe"` string to `"recipes": [...]` array.
4. **Mixins (2/2 audited against live Sable 2.0.7 + `bits_n_bobs` 2.3.5, `JAVA_25`, no refmap)**:
   - `RapierPhysicsPipelineMixin`: verified `RapierPhysicsPipeline#addConstraint(PhysicsPipelineBody, PhysicsPipelineBody, PhysicsConstraintConfiguration)` signature.
   - `compat.bitsnbobs.CogwheelChainPlacementInteractionMixin` (`@Pseudo`): verified `onClickInput(InputEvent$InteractionKeyMappingTriggered)` and updated `mc.screen` -> `mc.gui.screen()`.

## Verification
- `python toolchain\verify_jar.py out\jars\createaerophysicsgantry-1.2.1.jar --base-mods C:\oalgo_v3_test\game\mods`:
  - `44 classes, max_major=69, errors=0, warnings=0`
  - Zero GL / GLFW / `GlStateManager` references.
  - All 95 link-check entries are strictly `sable` / `simulated` (not present in `--base-mods`).
- **Caveat**: Not yet live-booted with the Aeronautics + Sable + Simulated bundle.
