# create-track-map-unofficial-fork (MC 26.4 / NeoForge 26.4.0.32-beta / Kotlin 2.4.21)

- **Artifact**: `out/jars/create-track-map-2.1-mc26.4.jar` (3,495,487 bytes)
- **SHA-256**: `E35B48A1F13EBC5B414A0450A932982CD19F631BE1223700B868E21774101402`
- **Mod ID**: `createtrackmap`
- **Bytecode**: Kotlin 2.4.21 / `JvmTarget.JVM_25` (class major `69`), 138 mod classes + 15 nested JiJ jars (`META-INF/jarjar/`, `ZIP_STORED`)
- **Verification**: `verify_jar.py` **PASS** (`errors=0, warnings=0, check_jar_links.py rc=0: 1831 changed classes, 0 new problems`)

## Key Changes
1. Migrated build to `port_template_kotlin` (Gradle 9.9.4, MDG 2.0.150, Kotlin 2.4.21 + serialization plugin 2.4.21, JVM 25).
2. `Extensions.kt`: `net.createmod.catnip.data.Couple` -> `net.createmod.catnip.api.data.Couple`; `ResourceKey.location()` -> `identifier()`.
3. `TrackMap.kt`: `src.hasPermission(4)` -> `src.permissions().hasPermission(Permissions.COMMANDS_OWNER)`.
4. `Server.kt`: removed unused internal `kotlinx.coroutines.internal.LockFreeLinkedListHead` import; added `FileSystemNotFoundException` fallback and normalized resource paths when enumerating `/assets/littlechasiu/ctm/static`.
5. `neoforge.mods.toml`: updated `modLoader="kotlinforforge"`, `loaderVersion="[6,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `kotlinforforge="[6,)"`, `create="[6.0.9,)"`.
6. `pack.mcmeta`: updated to `min_format: [104, 0]`, `max_format: [129, 0]`.
7. Nested JiJ (`META-INF/jarjar/`): preserved all 15 Ktor 3.3.0 / kotlin-css / kotlinx-io JARs as `ZIP_STORED` with `metadata.json`. Stripped the 8 unused optional `io/ktor/server/config/Hocon*` classes and `META-INF/services/io.ktor.server.config.ConfigLoader` from `ktor-server-core-jvm-3.3.0.jar` because nothing references them (TrackMap uses embedded CIO directly) and `com.typesafe:config` is not shipped.
