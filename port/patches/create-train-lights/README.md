# Create: Train Lights (`ctl`) — MC 26.4 Port

- **Target stack**: MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Architectury `23.2.3` (from `SharedLibs-Suite-26.4.jar`) / Java `25` (`--release 25`, bytecode major `69`) / Vulkan
- **Mod ID / Version**: `ctl` / `1.2.0-mc26.4`
- **Output JAR**: `out/jars/ctl-1.2.0-mc26.4.jar` (660,090 bytes, 39 classes)
- **SHA-256**: `958F0626F043AEEFE2DD573641229FDB8659EF0EC1872AE7CD250188E5BC1FF7`
- **Verification**: `verify_jar.py` → `PASS` (`39 classes, max_major=69, errors=0, warnings=0`), `check_jar_links.py rc=0: 39 changed classes, 0 new problems`.

## Key Changes
- **Metadata & resources**: Updated `gradle.properties`, `build.gradle`, `settings.gradle`, `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`), `pack.mcmeta` (`min_format=[104,0]`, `max_format=[129,0]`), `ctl.mixins.json` (`JAVA_25`, removed stale `refmap`). Normalized 18 recipes (flattened legacy object ingredients to string IDs) and generated 20 `assets/ctl/items/*.json` definitions.
- **Core MC 26.4 & Create 6.0.11 APIs**: `ResourceLocation` → `Identifier`, `DirectionProperty` → `EnumProperty<Direction>` (and `EnumProperty.create("h_facing", Direction.class, Direction.Plane.HORIZONTAL)`), `SoundType` → `BlockSoundSets`, `level.isClientSide` → `level.isClientSide()`, `net.createmod.catnip.lang.FontHelper` → `net.createmod.catnip.api.client.lang.FontHelper`, `CompoundTag.getIntOr`/`getBooleanOr`, `player.displayClientMessage(..., true)` → `player.sendOverlayMessage(...)`, removed `bus = EventBusSubscriber.Bus.MOD`, removed obsolete Registrate `.addLayer(() -> RenderType::cutout)` calls.
- **Mixin audit**: Rewrote `ContraptionControlsMovingInteractionMixin` to remove fragile `LocalCapture.CAPTURE_FAILHARD` (Create 6.0.11 already handles multi-carriage `ItemTags.WOODEN_DOORS` toggling natively). Now injects at `@At("RETURN")`, reads `ContraptionControlsMovement.getFilter(...)` and `contraption.isActorTypeDisabled(filter)`, null-checks `Carriage.anyAvailableEntity()`, and guards `minecraft:doors` excluding `ItemTags.WOODEN_DOORS` to avoid duplicate broadcasts.
