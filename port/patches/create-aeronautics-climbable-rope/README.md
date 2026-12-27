# create-aeronautics-climbable-rope — MC 26.4 Port

- **Mod ID**: `climbable_ropes`
- **Version**: `2.2.3`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Sable `2.0.7` / Simulated `1.3.2` / Java 25 (`--release 25`, class major 69)

## Changes
- `ClimbableRopesKeybinds`: Removed `org.lwjgl.glfw.GLFW` completely; migrated to `InputConstants.Type.KEYBOARD`, `InputConstants.KEY_LALT`, and `KeyMapping.Category.register(Identifier.fromNamespaceAndPath("climbable_ropes", "main"))`; added `key.category.climbable_ropes.main` to `en_us.json`.
- `ClimbPoseAligner`: Migrated `RenderPlayerEvent.Pre`/`Post` from `getEntity()` to `getRenderState()` (`AvatarRenderState#id` resolved via `mc.level.getEntity(...)`).
- `RopeRide`: `mc.gui.setOverlayMessage(...)` -> `mc.gui.hud.setOverlayMessage(...)`; `SoundEvents.WOOL_HIT` -> `SoundEvents.WOOL.hitSound().orElseThrow()`.
- `RopeRideDispatcher`: Migrated `MovementInputUpdateEvent` from `net.minecraft.client.player.Input` to `ClientInput` + `world.entity.player.Input` record replacement (zeroing directional inputs while preserving `jump`/`shift`/`sprint`).
- `PlungerRope`: `Direction#getNormal()` -> `Direction#getUnitVec3i()`.
- `ClimbPhysics`, `PlungerZiplineController`, `ClimbRig`, `ClimbRigs`, `LimbIk`: `Mth.clamp(...)` -> `Math.clamp(...)`.
- `ClimbAnimSyncPacket`, `ClimbAnimUpdatePacket`: `writeResourceLocation` / `readResourceLocation` -> `writeIdentifier` / `readIdentifier`.
- `LimbBend`: `poseStack.mulPose(Quaternionf)` -> `poseStack.rotate(Quaternionf)`; migrated `ModelPart.Polygon` (`vertices()`, `normal()` as `Vector3fc`) and `ModelPart.Vertex` (`x()`, `y()`, `z()`, `u()`, `v()`) to MC 26.4 record accessors.
- `ClimbRigs`: Updated `PlayerModel` import to `net.minecraft.client.model.player.PlayerModel` (non-generic); `poseStack.mulPose` -> `poseStack.rotate`; `PartPose` record accessors (`x()`, `y()`, `z()`); removed `model.hat.copyFrom(model.head)` since `hat` is now a child of `head` in MC 26.4.
- `HumanoidModelMixin`: Updated `setupAnim` target to `setupAnim(Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;)V` and resolved `AbstractClientPlayer` from `AvatarRenderState#id`.
- `PlayerModelMixin`: Updated `@Mixin(net.minecraft.client.model.player.PlayerModel.class)` and `translateToHand(AvatarRenderState, HumanoidArm, PoseStack)V` descriptor.
- `PlayerRendererMixin`: Updated `@Mixin(AvatarRenderer.class)` and targeted `submitLeftHand` / `submitRightHand`.
- `InventoryScreenMixin`: Retargeted from removed `InventoryScreen#renderEntityInInventory` to `EntityPortraitWidget#extractEntityInInventoryFollowsMouse(GuiGraphicsExtractor, int, int, int, int, float, float, Entity)V`.
- `ModelPartMixin`: Removed obsolete `@Inject(method = "copyFrom")` and propagated parent `LimbBend` to child overlay parts (`sleeve`/`pants`) inside `renderBent` so MC 26.4 child overlays bend with their parent limb.
- `PlayerSkyhookRendererMixin` & `PlayerSkyhookRendererAccessor`: Verified unchanged signatures (`hangingPlayers`, `beforeSetupAnim`, `afterSetupAnim`) against `Create-Suite-26.4.jar`.

## Verification
- `verify_jar.py --base-mods C:\oalgo_v3_test\game\mods`: **PASS** bytecode/manifest — 48 classes, `max_major=69`, `errors=0`, `warnings=0`, `0` GL/GLFW/GSM references.
- `check_jar_links.py` reports 60 `no class` entries, **all** strictly in `dev/simulated_team/simulated/...`, `dev/ryanhcode/sable/...`, or `foundry/veil/...` (not present in `C:\oalgo_v3_test\game\mods`); `0` non-sable/veil/aeronautics/simulated/offroad/sablecompanion link errors.

## Caveats
- Requires `simulated`, `sable`, and `create` at runtime (`entity_model_features` optional).
- `ClimbableRopesKeybinds` triggers one javac deprecation note (`KeyMapping.Category` / `KeyMapping` constructor); compiles cleanly with zero errors/warnings in `verify_jar.py`.
- `META-INF/accesstransformer.cfg` entries for `ModelPart$Polygon`, `ModelPart$Vertex`, and `ModelPart$Cube.polygons` are already public in MC 26.4 (kept intact as harmless no-ops).
- Note: `RopeRideDispatcher#onMovementInput` zeroes `ClientInput#keyPresses` directional flags; verify in-game that `moveVector` isn't already computed prior to the event (if drift occurs, also reset `moveVector` via AT/mixin).
