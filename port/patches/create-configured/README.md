# Create Configured (`create_configured`) — MC 26.4 Port

- **Upstream**: `create_configured-1.3.5.jar` (MC 1.21.1 / NeoForge)
- **Output JAR**: `out/jars/create_configured-1.3.5-mc26.4.jar`
- **SHA-256**: `7EDAD88F185A55CD00A891154C663FB72EB7C1B7CF13CDE80CC3940ADD76457D`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Java 25 (major `69`)
- **Dependencies**: `neoforge`, `minecraft`, `create` (required), `openpartiesandclaims` (optional)
- **Verification**: `verify_jar.py` PASS (`44 classes, max_major=69, errors=0, warnings=0, 63 changed classes, 0 new problems`)

## Key Migration Changes
1. **Metadata**: Fixed `gradle.properties` and `META-INF/neoforge.mods.toml` (`modId="create_configured"`, `version="1.3.5-mc26.4"`, `displayName="Create Configured"`, `loaderVersion="[13,)"`, optional `openpartiesandclaims`). Added `conditional-mixin-neoforge-0.6.4.jar` and `open-parties-and-claims-neoforge-26.4-0.34.1.jar` as `compileOnly`.
2. **Mixins (`JAVA_25`)**:
   - `StationScreenMixin`: Replaced `PacketDistributor.sendToServer` with `ClientPacketDistributor.sendToServer`, `renderComponentTooltip` with `setComponentTooltipForNextFrame`, `Component.contains` with `.getString().contains(...)`, and updated `renderWindow` injection target from `GuiGraphicsExtractor.renderItem` to `GuiGraphicsExtractor.item`.
   - `TrainMixin`: Unwrapped `CompoundTag.getInt`/`getIntArray` `Optional` returns and passed `int[]` to `putIntArray`.
   - `server.TrainMixin`: Updated `findCollidingTrain` return type descriptor to `Lnet/createmod/catnip/api/data/Pair;`.
3. **Catnip / MC 26.4 APIs**:
   - `CreateConfiguredClient`: Replaced removed `BaseConfigScreen` with NeoForge `ConfigurationScreen::new`.
   - `CCGuiTextures`: Migrated Catnip imports to `net.createmod.catnip.api.*`, renamed `getLocation()` to `getId()`, updated `blit` to pass `GuiPipeline.TEXTURED`.
   - `TrainPermissionChecks`: Replaced `player.hasPermissions(4)` with `player.permissions().hasPermission(Permissions.COMMANDS_OWNER)` and `disassembler.server` with `disassembler.level().getServer()`.
   - `ScreenUtils`: Replaced `Minecraft.getInstance().screen` with `Minecraft.getInstance().gui.screen()`.
   - `SoundUtils`: Passed `Holder<SoundEvent>` (`SoundEvents.UI_BUTTON_CLICK`) directly to `SimpleSoundInstance.forUI`.

## Caveats
- `Mods.java` still has a benign deprecation warning for `LoadingModList.get()`.
