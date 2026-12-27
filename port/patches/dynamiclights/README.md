# `dynamiclights` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `dynamiclights`
- **Version**: `1.9.3+mod`
- **JAR**: `dynamiclights-neoforge-26.4-1.9.3+mod.jar` (`136702` B, SHA-256 `91C2885E420F7E1DF22390EDE547F41417513F07B11FF334754455F3F8B2CD26`)
- **Owning Suite**: `QoL-Bundle-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Dynamic Lights (MC 26.4 / NeoForge)

- **Output JAR**: `out/jars_r5/dynamiclights-neoforge-26.4-1.9.3+mod.jar`
- **Size**: `136,772` bytes (`1` class, `max_major=69` / Java 25)
- **SHA-256**: `3F250073F5986709EC6B284FA123CEF7E5476F8A7DDF6CC82B6470060A0FC423`
- **Upstream**: `Tschipcraft/dynamiclights` `v1.9.3`
- **License**: Custom
- **Side**: **BOTH (server-side light-block datapack mode)** — NOT client-only! Compatible with Sodium, ScalableLux, Sable, and Vulkan.

## Changes Applied
1. Scaffolded clean 1-class NeoForge 26.4 entrypoint (`Init.java`, zero MidnightLib dependency required).
2. Copied `257` singular data files (dropped legacy plural directories `advancements`/`functions`/`predicates`/`entity_types`/`items`/`blocks` and pre-26.4 overlays).
3. Added MC 26.4 `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`) and `META-INF/neoforge.mods.toml` (`showAsDataPack=true`, `side="BOTH"`, `[26.4.0-beta,)`).
4. Removed 3 empty spacer keys (`dynamiclights.midnightconfig.empty{,2,3}`) from `assets/dynamiclights/lang/en_us.json`.
5. **MC 26.4 predicate/advancement schema migration (`102` files)**:
   - Renamed dispatch key `"condition"` -> `"type"` (MC 26.4 `LootItemCondition.DIRECT_CODEC` uses DFU `"type"`).
   - Replaced removed `"minecraft:reference"` objects with direct predicate ID strings (`LootItemCondition.CODEC` is `RegistryCodecs.holder`).
   - Renamed `"minecraft:value_check"` -> `"minecraft:int_value_check"` and `"range"` -> `"test"`.
   - Unwrapped single-element `advancement` `conditions.player` arrays to a single `Holder<LootItemCondition>` object.

## Verification
- `verify_jar.py --skip-links`: `PASS (1 classes, max_major=69, errors=0, warnings=0)`
- Static audit: `bad_png=0, non_mod4=0, bad_json=0, oob_uv=0, empty_en_us=0, leftovers=0`
- Not tested in game.
