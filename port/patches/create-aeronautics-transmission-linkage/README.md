# Create Aeronautics: Transmission & Linkage (`aeronautics_utility_objects`) — MC 26.4 Port

- **Source version**: `0.2.9`
- **Target stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11`, Sable `2.0.7`, Simulated `1.3.2`, Java 25 (`--release 25`, bytecode major `69`), Vulkan / SDL3
- **Output JAR**: `out/jars/aeronautics_utility_objects-26.4-0.2.9.jar`
- **Size**: `740,392` bytes
- **Classes**: `131`
- **Max bytecode major**: `69` (Java 25)
- **SHA-256**: `D7AF96EF75879C49A9B76B3C115F626CEEE004BAFFA6800B29FB819FA87E9D5D`

## Verification

- `toolchain/verify_jar.py` against `test-sandbox/base_mods` + `work/aero-deps` (all 131 classes resolved against MC 26.4, NeoForge 26.4, Create-Suite 26.4, Sable 2.0.7, Simulated 1.3.2, Aeronautics 1.3.2, Offroad 1.3.2, Veil 4.4.1):
  - `[PASS] aeronautics_utility_objects-0.2.9.jar: 131 classes, max_major=69, errors=0, warnings=0`
  - `[LINK] check_jar_links.py rc=0: 131 changed classes, 0 new problems`
  - `SUMMARY: jars=1 errors=0 warnings=0`
- Zero `org/lwjgl/opengl/`, `org/lwjgl/opengles/`, `org/lwjgl/glfw/`, `GlStateManager`, or `blaze3d/opengl/` references.
- All 5 remaining common mixins (`KineticBlockEntityTickMixin`, `KineticEffectHandlerMixin`, `SwivelBearingBlockEntityAccessor`, `SwivelBearingCogwheelBlockEntityMixin`, `SwivelBearingPlateBlockEntityMixin`) present and targeting `JAVA_25`.

## Key Changes

See `changes.patch.txt` for the full summary.

## Caveats / Notes

- `BlockRenderDispatcherMixin.java` was removed (already dropped from `aeronautics_utility_objects.mixins.json` as obsolete in MC 26.4).
- `WrenchRemovalHelper.removeWithDrops`: removed `BlockEvent.BreakEvent` (removed in NeoForge 26.4); uses `Inventory.placeItemBackInInventory(stack, Prediction.SERVER_ONLY)` and 5-arg `BlockState.spawnAfterBreak(serverLevel, pos, ItemStack.EMPTY, true, player)`.
- `HydraulicConnectionHeadMenu`, `DampingStressBearingBlockEntity`, and `UniversalJointBlockEntity` now implement `IMenuProviderExtension#writeClientSideData` instead of using the removed 2-arg `Player.openMenu(MenuProvider, Consumer<RegistryFriendlyByteBuf>)`.
- `ModBlocks` and `ModItems` explicitly call `Properties.setId(ResourceKey)` (plus `useBlockDescriptionPrefix()` on block items) to avoid MC 26.4 `Item id not set` / `Block id not set` startup crashes.
- `assets/aeronautics_utility_objects/models/item/item.json` has no matching item definition (it is a parent template, not a registered item).
- `ConnectionPreviewRenderer` and `HydraulicRodTargeting` now use `RenderLevelStageEvent.AfterTranslucentBlocks` / `AfterOpaqueFeatures` with `DefaultSuperRenderTypeBuffer.getInstance()`, `RenderTypes.translucentMovingBlock()` / `RenderTypes.lines()`, and `VertexConsumer.setLineWidth(1.0F)` for Vulkan compliance.
- Runtime smoke testing in MC 26.4 client/server has not been run yet by this helper.
