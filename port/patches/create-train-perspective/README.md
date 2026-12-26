# Create: Train Perspective (`create-train-perspective`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **JAR**: `out/jars/create_train_perspective-1.1.1-mc26.4.jar`
- **Mod ID / Version**: `create_train_perspective` / `1.1.1-mc26.4`
- **SHA-256**: `BB26958144C2A5E0B0487BA8D1B239FC10DF97EB3000BBD50386F3E6E7CC8EA1`
- **Java / Bytecode**: Java 25 (`--release 25`, max class major `69`)
- **Verifier**: `verify_jar.py` -> **PASS** (18 classes, 0 errors, 0 warnings, 0 new link problems, strict JSON/mcmeta valid)

## Key Changes
- Updated `neoforge.mods.toml`, `pack.mcmeta`, `create_train_perspective.mixins.json` (`JAVA_25`, removed refmap).
- Bulk remapped `ResourceLocation` -> `Identifier`, `MultiBufferSource` -> Create bridge.
- `CameraMixin`, `GameRendererMixin`, `LivingEntityRendererMixin`: `displayClientMessage` -> `sendOverlayMessage`, `mainCamera.getEntity()` -> `mainCamera.entity()`, `poseStack.mulPose` -> `poseStack.rotate`, `require = 0` for 26.4 targets.
- `ModConfigScreenFactory`: `BuiltInRegistries.ENTITY_TYPE.get(id).map(Holder::value)`.
