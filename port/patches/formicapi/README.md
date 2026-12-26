# Formic API (`formicapi`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **JAR**: `out/jars/formicapi-2.5.1-mc26.4.jar`
- **Mod ID / Version**: `formicapi` / `2.5.1-mc26.4`
- **SHA-256**: `49F8835984A188264684C88903B66AD649844987DBFEC3E9861423CADDF4BBC3`
- **Source**: `sources/formicapi/decompiled/` (`formicapi-1.21.1-2.5.1.jar`)
- **Java / Bytecode**: Java 25 (`--release 25`, max class major `69`)
- **Verifier**: `verify_jar.py` -> **PASS** (85 classes, 0 errors, 0 warnings, 0 new link problems)
- **Downstream unblocked**: `create-crowns`

## Key Changes
1. **Metadata & Pack**:
   - Updated `META-INF/neoforge.mods.toml`: `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.11,)"`.
   - Updated `pack.mcmeta`: `min_format: [104, 0]`, `max_format: [129, 0]`.
   - Updated `formicapi.mixins.json`: `compatibilityLevel: "JAVA_25"`, removed stale `refmap`.
2. **Create 6.0.11 / Catnip 26.4 Package Moves**:
   - `net.createmod.catnip.config.ConfigBase` -> `com.simibubi.create.infrastructure.config.ConfigBase`.
   - `net.createmod.catnip.data.Pair` -> `net.createmod.catnip.api.data.Pair`.
   - `net.createmod.catnip.lang.*` -> `net.createmod.catnip.api.lang.*`.
   - Replaced client-only `LangNumberFormat` call in `FormicApiLang` with a thread-safe server-safe `DecimalFormat`.
3. **MC 26.4 / NeoForge 26.4 APIs**:
   - `ResourceLocation` -> `Identifier`.
   - Removed unavailable `org.lwjgl.system.NonnullDefault` annotations (23 files).
   - `ModConfig.Type.COMMON` -> `ModConfig.Type.LOCAL`.
   - `AddReloadListenerEvent` -> `AddServerReloadListenersEvent` with explicit `Identifier` keys.
   - `FMLEnvironment.dist` -> `FMLEnvironment.getDist()`.
   - Rewrote `PacketInit` & `FullTableBased` packets from legacy `CatnipPacketRegistry` to NeoForge 26.4 `RegisterPayloadHandlersEvent` + `CustomPacketPayload`.
   - Migrated `FloatMapDataLoader`, `TwoDSparceTabulatedFunctionLoader`, `TwoDTabulatedFunctionLoader` from Gson `SimpleJsonResourceReloadListener` to `SimplePreparableReloadListener<Map<Identifier, JsonElement>>` using `FileToIdConverter`.
   - `Event.java`: `registryOrThrow`/`registry` -> `lookupOrThrow`/`lookup`; added `@EventBusSubscriber(modid = "formicapi")` and `ServerStoppedEvent` handler clearing static `registryAccess` to prevent old-world `RegistryAccess$Frozen` leaks.
   - `SpecificRealGasState`: updated `CompoundTag.getFloat(...)` Optional returns to `getFloatOr(...)` / `.orElse(null)`.
   - `MBStructureBlock`: removed obsolete `CODEC`/`codec()`, `PushReaction.BLOCK` -> `PushReaction.IMMOVEABLE`, `IWrenchable.super.onSneakWrenched`, updated `IClientBlockExtensions.addHitEffects` signature.
   - `CommandsInit`: `net.minecraft.Util` -> `net.minecraft.util.Util`.
   - `CodecUtil`: added explicit generic typing for `Pair<List<K>, List<V>>`.
