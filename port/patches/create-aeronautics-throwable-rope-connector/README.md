# Create Aeronautics: Throwable Rope Connector (`create_aeronautics_throwable_rope_connector` `0.5.1`) — MC 26.4 Port

- **JAR**: `out\jars\create_aeronautics_throwable_rope_connector-26.4-0.5.1.jar`
- **Size**: `201,635` bytes
- **Classes**: `39` (`max_major=69`, Java 25 `--release 25`)
- **SHA-256**: `8B0273598F2918206070238E66DE474EAEC5E320908F657D4B0B8427D1AF3F9E`
- **Verification**: `verify_jar.py`: `PASS`, `errors=0, warnings=0`, `0` GL/GLFW/GlStateManager, `0` non-`sable`/`simulated` link errors (all 42 `check_jar_links.py` items are strictly `dev/ryanhcode/sable/*` and `dev/simulated_team/simulated/*`).

## Changes
1. **Metadata & Resources**:
   - Normalized `META-INF/neoforge.mods.toml` (`modLoader="javafml"`, `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.10,)"`, `aeronautics_bundled="[1.3.0,)"`, `simulated="[1.3.0,)"`).
   - Updated `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
   - Generated 3 `assets/create_aeronautics_throwable_rope_connector/items/*.json`.
   - Flattened 10 recipe ingredients in `data/create_aeronautics_throwable_rope_connector/recipe/*.json`.
2. **MC 26.4 / NeoForge 26.4 / Create-Suite-26.4 / SDL3 API Migration**:
   - Zero GLFW: `MountedRopeLauncherClientInput` migrated from `GLFW.glfwGetMouseButton` / `InputConstants.isKeyDown(window, key)` to `InputConstants.isKeyDown(key)` / `sprint.isDown()` (`InputConstants.Type.KEYBOARD`), `minecraft.gui.screen()` / `gui.overlay()`, `sendOverlayMessage`, `ClientPacketDistributor.sendToServer`.
   - `ModBlocks` / `ModItems` / `ModEntityTypes` / `ModBlockEntityTypes`: `registerBlock`, explicit `.setId(ResourceKey<Item>)`, `EntityType.Builder#build(ResourceKey)`, `new BlockEntityType<>(factory, block)`.
   - `MountedRopeLauncherBlock`: `EnumProperty<Direction>`, 6-arg `neighborChanged` (`Orientation`), `affectNeighborsAfterRemoval`.
   - `MountedRopeLauncherBlockEntity`: migrated `ItemStackHandler`/`IItemHandler` -> `CreateItemStackHandler`/`ResourceHandler<ItemResource>` (`Capabilities.Item.BLOCK`), `CompoundTag` Optionals (`get*Or`, `UUIDUtil.CODEC`, `ItemStack.CODEC` with `NbtOps.INSTANCE`), `startRiding(seat, true, true)`, `Math.clamp`, `Vec3.atCenterOf`.
   - `MountedRopeLauncherSeatEntity`: `ValueInput`/`ValueOutput`, `hurtServer`.
   - `ThrowableRopeConnectorProjectile`: `throwableitemprojectile.ThrowableItemProjectile`, `ValueInput`/`ValueOutput`, `spawnAtLocation(ServerLevel, ItemStack)`, `SoundEvents.CHAIN.placeSound()`, `ParticleTypes.POOF` on entity event 3.
   - `ThrowableRopeConnectorItem` / `RopeConnectorLauncherItem`: `InteractionResult`, `ItemUseAnimation`, `TooltipDisplay` 5-arg `appendHoverText`, `getSelectedSlot()`, `addCooldown(ItemStack, int)`.
   - `ThrowableRopeConnectorProjectileRenderer` / `MountedRopeLauncherSeatRenderer`: MC 26.4 `EntityRenderState` + `SubmitNodeCollector` + `ItemModelResolver`.
   - `CreateAeronauticsThrowableRopeConnectorClient`: `DependentDeferredRegister` for entity/block-entity renderers, `FMLEnvironment.getDist()`.
   - `MountedRopeLauncherRenderer` / `RopeConnectorLauncherItemRenderer`: `CachedBuffers`, `MultiBufferSource`, `RenderTypes.solidMovingBlock()`, `PoseStack.rotate(...)`, `catnip.api.client.animation.AnimationTickHolder`.
   - `CreateSimulatedIntegration`: `BuiltInRegistries.*.getValue(...)`.
   - `AnchorProtection`: dropped absent `FTBChunksAPI` import (uses vanilla `mayInteract` + `CommonHooks.fireBlockBreak`).
   - `MountedLauncherJadePlugin`: migrated to Jade 26.4.1 (`NbtOps.INSTANCE`, `getBooleanOr`, text-only tooltip without removed `IElementHelper`).

## Caveats
- `ThrowableRopeConnectorProjectileRenderer` renders the projectile item via `ItemStackRenderState` (custom trailing rope-line quad helper dropped for clean MC 26.4 SubmitNodeCollector rendering).
- `RopeConnectorLauncherItem` omits legacy `IClientItemExtensions` / `SimpleCustomRenderer` hook (uses standard data-driven item model definition).
- `AnchorProtection` omits optional FTB Chunks claim check because `FTBChunksAPI` is absent from `FTB-Suite-26.4.jar`.
- `MountedRopeLauncherClientInput` uses `sprint.isDown()` for mouse-bound sprint removal modifier instead of raw GLFW polling.
