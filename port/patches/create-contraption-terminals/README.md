# create-contraption-terminals (MC 26.4 Port)

- **Mod ID**: `createcontraptionterminals`
- **Version**: `1.4.0-mc26.4`
- **Target Stack**: Minecraft 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 (`Create-Suite-26.4.jar`) / Tom's Simple Storage 2.13.0 (`Storage-Addons-Suite-26.4.jar`) / Java 25 (`--release 25`, bytecode major 69) / Vulkan
- **Verification**: `verify_jar.py` PASS (17 classes, max_major=69, errors=0, warnings=0, `check_jar_links.py` 0 new problems)

## Key Porting Changes
- Removed obsolete `data/DataGenerators.java` (all runtime resources extracted directly from original JAR).
- Updated `pack.mcmeta` (`min_format: 104, max_format: 129`), `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.9,)"`, `toms_storage="[2.4.1,)"`), and `cct.mixins.json` (`JAVA_25`).
- `ContraptionWorld.java`: `isClientSide` -> `isClientSide()`; migrated `loadWithComponents`/`saveWithoutMetadata` to `TagValueInput`/`TagValueOutput` with `ProblemReporter.ScopedCollector`.
- `TerminalInteraction.java`: `isClientSide` -> `isClientSide()`.
- `ITerminal.java`: migrated legacy `IItemHandler`/`ItemHandlerHelper` to NeoForge 26.4 Transfer API (`ResourceHandler<ItemResource>`, `ItemResource.of(...)`, `Transaction.openRoot()`); replaced `Mth.clamp(int,int,int)` with `Math.clamp`.
- `CCTPonderPlugin.java`, `ClientRegistration.java`, `PonderScenes.java`: updated Ponder API packages to `net.createmod.ponder.api.client.*` and `ResourceLocation` -> `Identifier`.
