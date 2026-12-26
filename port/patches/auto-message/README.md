# AutoMessage — MC 26.4 / NeoForge 26.4.0.32-beta Port

**Status:** Built, `check_jar.py` OK, `check_json_26_4.py` `ERR=0 WARN=0 INFO=0` (**not tested in game**)  
**License:** `Unlicense` (verified in upstream root `LICENSE`, GitHub API SPDX `Unlicense`, and `gradle.properties`; note: Modrinth metadata has been observed listing `ARR`, so this PR contains code/metadata diff only with no binary assets or jars).

## Upstream & Artifact
- **Upstream:** `https://github.com/Mods-For-Lupin-OLD/Auto-Message`
- **Branch / Commit:** `1.21.9` @ `4c3f80ca3229d9a6891fd273ca58f2a2499cce55`
- **Artifact:** `automessage-neoforge-26.4-26.4-3.0.0.jar` (`55,084` bytes, `26` classes, max class major `69` / Java 25, `52` entries)
- **Toolchain:** Standalone NeoForge `26.4.0.32-beta`, `net.neoforged.moddev 2.0.150`, Gradle `9.9.4`, Java `25`
- **Dependencies (`META-INF/neoforge.mods.toml`):**
  - `neoforge` required `[26.4,)`
  - `minecraft` required `[26.4,26.5)`
  - `monolib` required `[2.1.0,)` (compiled against `monolib-neoforge-26.4-4.1.2.jar` with legacy `com.cursee.monolib.api.common.sailing.SailingApi` bridge)

## Patch (`changes.patch.txt`)
Code and text metadata diff only (`17,612` bytes, `9` files, UTF-8 without BOM, no binary assets or jars, passes strict `git apply --check` on upstream `1.21.9` @ `4c3f80c`):
- `net.minecraft.resources.ResourceLocation` -> `net.minecraft.resources.Identifier` (`AutoMessage`, `AutoMessageClient`, `AutoMessageServer`, `MessageServiceUtil`, `ModBlocks`, `ModItems`, `ModRegistryNeoForge`).
- `Player.displayClientMessage(Component, false)` -> `sendSystemMessage(Component)` and `displayClientMessage(Component, true)` -> `sendOverlayMessage(Component)` (`AutoMessageClient`, `AutoMessageServer`).
- `ServerPlayer.getTags()` -> `entityTags()` (`AutoMessageServer`).
- `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: updated loader/dependency placeholders and dropped empty `[[mixins]]` declarations.
- `common/src/main/resources/pack.mcmeta`: updated to MC 26.4 format (`min_format: 104`, `max_format: 129`).

## Excluded / Upstream Notes
- `fabric/` subproject excluded (NeoForge-only port).
- `META-INF/neoaccesstransformer.cfg` omitted (empty file upstream).
- `automessage.mixins.json` and `automessage.neoforge.mixins.json` omitted along with 5 unreferenced mixin Java files (`LivingEntityMixin`, `LocalPlayerMixin`, `MinecraftMixin`, `ServerPlayerMixin`, `NeoForgeTitleScreenMixin`): both mixin configs had empty `mixins`/`client`/`server` arrays upstream, so `onDeath`/`onRespawn` hooks remain inactive just as in upstream `1.21.9`.
- **Not tested in game.** Runtime behavior with `monolib-neoforge-26.4-4.1.2.jar` (including the legacy `SailingApi` bridge) should be verified before gameplay.
