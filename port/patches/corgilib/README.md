# corgilib (CorgiLib) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `CorgiTaco/CorgiLib` (`1.21.11` @ `32e38ec`, license: `LGPL-3.0-only`)
- **Artifact:** `Corgilib-NeoForge-26.4-9.0.0.1.jar` (`dev.corgitaco:Corgilib-NeoForge:26.4-9.0.0.1`)
- **Verification:** `testzip()==None`, max class major `69` (Java 25), `0` GL/GLFW/`GlStateManager` refs
- **Patch diff:** `changes.patch.txt`

## Summary of 26.4 Changes
- **Build & Toolchain:**
  - Migrated `NeoForge/build.gradle.kts` from Architectury Loom to `net.neoforged.moddev:2.0.150` + `com.gradleup.shadow:9.3.0` targeting NeoForge `26.4.0.32-beta`, Minecraft `26.4`, and Java `25`, compiling `Common` sources directly and relocating `blue.endless.jankson`.
  - Updated `gradle-wrapper.properties` to Gradle `9.2.0` and `gradle.properties` (`minecraft_version=26.4`, `neoforge_version=26.4.0.32-beta`).
  - Converted `corgilib.accesswidener` to `NeoForge/src/main/resources/META-INF/accesstransformer.cfg`, updated `neoforge.mods.toml` (`LGPL-3.0-only`, `neoforge [26.4,)`, `minecraft [26.4, 26.5)`), and set `corgilib-common.mixins.json` `compatibilityLevel` to `JAVA_25`.
- **26.4 API & Mixin Updates:**
  - Updated `CorgiLibNeoForge` and `NeoForgePlatform` from `DataPackRegistryEvent.NewRegistry` (`dataPackRegistry`) to `NewDatapackRegistryEvent` (`worldRegistry`).
  - Replaced `org.lwjgl.glfw.GLFW` key constants in `StructureBoxEditor` with `InputConstants.KEY_LSHIFT` / `KEY_LCONTROL` and updated `InputConstants.isKeyDown(keyValue)`.
  - Replaced `Player.displayClientMessage` with `sendSystemMessage` / `sendOverlayMessage` in `AnnouncementInfoClientTicker`, `StructureBoxEditor`, and `MixinStructureBlock`.
  - Updated `RenderUtils` to accept `VertexConsumer` directly instead of removed `MultiBufferSource`.
  - Updated `EntityTypeTagFilter` (`entity.is(...)`), `EveryAmountOfDaysCondition` / `TimeOfDayCondition` (`getOverworldClockTime()`), `InsideStructureTagCondition` (`startsForStructure(chunkX, chunkZ, ...)`), `MixinServerLevel` (`Level` constructor), `EntityIsInsideStructureTrackerUpdatePacket` / `UpdateStructureBoxPacketC2S` (`ByteBufCodecs.fromCodecTrusted`), `CodecUtil` (`Difficulty::getSerializedName`, `0xFFFFFF`), and `PlaceAllCommand` (`SuggestionContext`, `Feature` / `Registries.FEATURE`, `EntityTypes.TEXT_DISPLAY`, `BlockStateArgument.block()`, `getStructureTemplateManager()`, `getRandom()`, `ChunkPos.containing`, and `Structure.generate` with `Climate.Sampler`).
