# Fragmentum: MC 26.4 port

- **Slug:** `fragmentum`
- **Upstream repository:** `https://github.com/ObscuriaLithium/Fragmentum`
- **Branch / commit:** `legacy/26.1` @ `016b66ffb430531ec39275df6b63405977839ad4`
- **Licence (`LICENSE.md` at that commit):** Obscuria Ecosystem License (OEL) v1.3 (custom restricted license; Section 1.5 permits private modification, Section 2 forbids public redistribution of modified JARs).
- Private LAN server use, patch only: do not redistribute the modified jar or its assets.
- **Mod id / version:** `fragmentum` / `4.1.0`
- **Dependencies:** `minecraft` `[26.4,26.5)`, `neoforge` `[26.4,)`; bundles `dev.isxander:yet-another-config-lib:3.9.12+26.4-neoforge` via JarJar; compiles against `fuzs.forgeconfigapiport:forgeconfigapiport-common-neoforgeapi:26.4.4`.
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.1`, Java 25
- **Built jar:** `fragmentum-neoforge-26.4-4.1.0.jar` (`1383835` bytes, SHA-256 `7d6a411a1d47694c9ac435e9886d11a44cd7ce47c2d74b6ef4855ca28c2aa384`)

## Changes

- Build / metadata: bumped `net.neoforged.moddev` `2.0.141` -> `2.0.150`, Gradle `9.4.0` -> `9.4.1`, `minecraft_version=26.4`, `neo_form_version=26.4-1`, `neoforge_version=26.4.0.32-beta`, `config_version=26.4.4`, `yacl_version=3.9.12`; NeoForge-only build (dropped `fabric` include and `dev.obscuria.hekate` / `modrinth` publishing plugins); removed upstream local Maven URI `/Users/obscuria/Modding/maven` from `settings.gradle` and `buildSrc/src/main/groovy/multiloader-common.gradle`; dependency ranges `[26.4,26.5)` and `[26.4,)`; `pack.mcmeta` `min_format: 104`, `max_format: 129`; `compatibilityLevel: "JAVA_25"` in both mixin configs and moved `client.MixinClientTooltipComponentManager` into the `client` array.
- `neoforge/dependencies.gradle`: added `api(...)` alongside `jarJar(...)` for `dev.isxander:yet-another-config-lib:${yacl_version}+${minecraft_version}-neoforge` (bundled in `META-INF/jarjar/yet-another-config-lib-3.9.12+26.4-neoforge.jar`).
- `FragmentumLayer.java`: migrated `Pack.ResourcesSupplier` from `openPrimary` / `openFull` to `openMetadata(PackLocationInfo)` and `openResources(PackLocationInfo, Pack.Metadata)`.
- `_RichTextTags.java`: replaced removed `ChatFormatting.getByName(arg)` with `TextColor.parseColor(arg)`.
- `NeoForgeConfigService.java`: migrated `ModConfig.Type.COMMON` -> `LOCAL` and `SERVER` -> `SYNCED`.
- `NeoForgeRegistrar.java`: migrated `DataPackRegistryEvent.NewRegistry#dataPackRegistry` to `NewDatapackRegistryEvent#worldRegistry`.
- `NeoForgeClientRegistrar.java`: migrated `RegisterParticleProvidersEvent` and `EntityRenderersEvent.RegisterRenderers` to `RegisterEvent` over `ClientRegistries.{PARTICLE_PROVIDER,ENTITY_RENDERER,BLOCK_ENTITY_RENDERER}` (using `ParticleResources.instantiateSpriteParticleRegistration` for sprite particles).

## Removed or degraded

- None (all core features, registries, config service, built-in packs, rich text, and client/server hooks preserved). Note: `aquamirae` (main pack consumer of Fragmentum) is not yet ported to 26.4 (`ObscuriaLithium/Aquamirae` has no 26.x branch).

## Build and checks

- `:neoforge:build`: `BUILD SUCCESSFUL` (no tests in project).
- `check_jar.py`: `OK` (`152 classes, max major 69, 198 entries`, 0 OpenGL/GLFW/`GlStateManager`/Fabric references).
- Mixin targets verified statically via `javap` against MC/NeoForge 26.4 bytecode: `MinecraftServer.{runServer,saveEverything,stopServer}`, `ServerPacksSource.createPackRepository`, `CreateWorldScreen.openCreateWorldScreen`, `Minecraft.<init>` (`PackRepository.<init>`), and `ClientTooltipComponentManager.createClientTooltipComponent`.
- `git apply --reverse --check`: OK.
- Not tested in game.
