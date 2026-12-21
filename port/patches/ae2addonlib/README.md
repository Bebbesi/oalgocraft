# AE2AddonLib (`ae2addonlib`) — MC 26.4 NeoForge Port

- **Mod ID:** `ae2addonlib`
- **License:** LGPL-3.0-only
- **Upstream repository:** `https://github.com/pedroksl/ae2addonlib`
- **Upstream base commit:** `5b48a86`
- **Target version:** `26.4.0` for Minecraft `26.4` / NeoForge `26.4.0.32-beta` / JDK 25
- **Packaging:** Bundled via Jar-in-Jar inside `AdvancedAE-26.4.0.jar` (`META-INF/jarjar/ae2addonlib-26.4.0.jar`).

## Summary of Changes

- Updated `build.gradle`, `gradle.properties`, `settings.gradle`, and `src/main/neoforge.mods.toml` for MC `26.4` / NeoForge `26.4.0.32-beta` / JDK 25.
- Migrated fluid/GUI widgets, client network handler, connected-texture models, `FluidRegistry`, `FluidDefinition`, and `HotkeyRegistry` to MC 26.4 (`GuiGraphicsExtractor`, `Identifier`, NeoForge 26.4 transfer/rendering APIs).
- Fixed `ColoredItemTintSource.ID` from `AE2AddonLib.makeId("fluidColor")` (illegal uppercase `'C'` in MC `Identifier` path -> `IdentifierException` / `ExceptionInInitializerError` on client `RegisterEvent`) to `AE2AddonLib.makeId("fluid_color")`.

## Verification

- Embedded JiJ jar `META-INF/jarjar/ae2addonlib-26.4.0.jar` (`198,406 B`, SHA256 `58b2cd80d7c2ca721048696437c166390b6d02a55fbb0a4704713c0027fbfddb`).
- Bytecode scan: `0/0/0/0/0 GL11=0`.
- ASM `VerifyJars`: `94` classes, `716` methods, `fail=0`, `testzip=None`, `sigs=0`.
- Booted cleanly inside `AdvancedAE-26.4.0.jar` on isolated NeoForge `26.4.0.32-beta` (`Done (0.573s)!`, 0 errors).
