# Tips (`tips`)

- **Upstream:** https://github.com/Darkhax-Minecraft/Tips (branch `1.21.1`)
- **License:** `LGPL-2.1-only`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, JDK 25, Gradle `9.4.1`, ModDevGradle `2.0.150`
- **Side:** Client-only (`mod_client_only=true`)
- **Dependencies:** `bookshelf` (`[26.4, 26.5)`) + `prickle` (`[26.4, 26.5)`) via `Darkhax-Suite-26.4.jar`
- **Staged jar:** `tipsmod-neoforge-26.4-26.4.0.0.jar` (`122,290 B`)
- **SHA256:** `3fcb1e4b8074a151c48e976c3de0171fbeb384f8f1170024d2298391ac5c5323`
- **Verification:** `0/0/0/0/0 GL11=0` (`20` classes), `VerifyJars: classes=20 methods=235 fail=0`, `testzip=None`, `sigs=0`, isolated NeoForge `26.4.0.32-beta` server boot with `Darkhax-Suite-26.4.jar`: `Done (0.428s)!` (`0` errors).
- **Patch:** `changes.patch.txt` (UTF-8 no-BOM, LF, relative paths only)

## Summary of MC 26.4 Changes
- Updated Gradle toolchain to Java 25, ModDevGradle `2.0.150`, NeoForm `26.4-1`, NeoForge `26.4.0.32-beta`, scoped `settings.gradle` to `common` + `neoforge`, compiling against `Darkhax-Suite-26.4.jar`.
- Migrated `ResourceLocation` -> `Identifier` across 8 source files and `ResourceKey.location()` -> `ResourceKey.identifier()`.
- Updated `MixinScreen.java` target to `Screen.extractRenderStateWithTooltipAndSubtitles(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V` (`tipsmod.mixins.json` `"client"`-only).
- Updated `TipRenderer.java` to `GuiGraphicsExtractor.text(...)` with opaque `0xffffffff` text color.
- Updated `TipManager.java` to `SimpleJsonResourceReloadListener<JsonElement>` using `ExtraCodecs.JSON` and `FileToIdConverter.json("tips")`, with legacy 1.20 tip JSON normalization (`"tip"` / missing `"type"` -> `"type": "tipsmod:simple"`, `"text": ...`) so `deep_aether`'s 5 `assets/aether/tips/*.json` files load with 0 errors.
- Updated `ConditionRules.java`, `RuleGroup.java`, and `SimpleTip.java` to Bookshelf 26.4 `MapCodecHelper` (`optionalCodec`, `setCodec`).
- Removed 7 obsolete MC 1.21.1 screen references from `VanillaScreenIds.java`.
- Removed unused `"refmap": "${mod_id}.refmap.json"` and `MixinTextureManager` from `common/src/main/resources/tipsmod.mixins.json`, and migrated `TipManager.INSTANCE` registration to `AddClientReloadListenersEvent` (`tipsmod:tips`) inside a client-guarded `NeoForgeMod.ClientHooks` helper (fixes NeoForge 26.4 `IllegalArgumentException: A non-vanilla reload listener ... was added via mixin before the AddClientReloadListenerEvent`).
