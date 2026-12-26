# create-aeronautics-dyeable-ropes — MC 26.4 Port

- **Mod ID**: `dyeable_ropes`
- **Version**: `1.2.4`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Sable `2.0.7` / Simulated `1.3.2` / Java 25 (`--release 25`, class major 69)

## Changes
- `DyedStrandSavedData`: Migrated from `SavedData.Factory` + NBT `load`/`save` to `SavedDataType<DyedStrandSavedData>` + `Codec<DyedStrandSavedData>` (`UUIDUtil.STRING_CODEC` -> `DyeColor.CODEC`).
- `ClientDyedStrandColors`: Replaced removed `DyeColor#getTextureDiffuseColor()` with an explicit vanilla ARGB switch table.
- `DyeableRopesClientEvents`: `dye.getDyeColor()` -> `DyeColor.getColor(stack)`; `PacketDistributor.sendToServer` -> `ClientPacketDistributor.sendToServer`; `player.swing(hand)` -> `player.swing(hand, SwingAnimation.DEFAULT, true)`.
- `DyeableRopesNetwork`: `dye.getDyeColor()` -> `DyeColor.getColor(stack)`.
- `DyeableRopesSpriteShifts`: `net.createmod.catnip.render.*` -> `net.createmod.catnip.api.client.render.*`.
- `DyeableRopesPonderPlugin`: `net.createmod.ponder.foundation.registration.*` -> `net.createmod.ponder.impl.client.registration.*`.
- `RopeStrandRendererMixin`: Updated `SuperByteBuffer` target descriptor and return/param type to `com.simibubi.create.foundation.render.CreateSuperByteBuffer`.
- `RopeWinchRendererMixin`: Updated target method from `renderComponents` to exact `renderSafe(...)` descriptor, `CreateSuperByteBuffer`, and `net.createmod.catnip.api.client.render.SpriteShiftEntry` (verified via `javap -c` against `simulated-neoforge-26.4-1.3.2.jar`).
- `RopeConnectorRendererMixin`: Updated target method to exact `renderSafe(...)` descriptor and `CreateSuperByteBuffer` (verified via `javap -c`).
- Remaining mixins (`RopeItemMixin`, `ClientRopeItemHandlerMixin`, `RopeStrandHolderBehaviorMixin`, `RopeStrandHolderBehaviorAccessor`) verified via `javap -c` against `simulated-neoforge-26.4-1.3.2.jar`.

## Verification
- `verify_jar.py --base-mods C:\oalgo_v3_test\game\mods`: **PASS** bytecode/manifest — 22 classes, `max_major=69`, `errors=0`, `warnings=0`, `0` GL/GLFW/GSM references.
- `check_jar_links.py` reports 21 `no class` entries, **all** strictly in `dev/simulated_team/simulated/...` (not present in `C:\oalgo_v3_test\game\mods`); `0` non-aeronautics/simulated/sable/veil link errors.

## Caveats
- Requires `simulated`, `sable`, and `create` at runtime (`dye_depot` optional).
- `DyedStrandSavedData` uses a new codec-backed `SavedDataType` (`dyeable_ropes:dyeable_ropes_strand_colors`), which will not migrate pre-26.4 NBT entries automatically.
