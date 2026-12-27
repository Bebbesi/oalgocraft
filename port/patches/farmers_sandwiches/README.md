# `farmers_sandwiches` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `farmers_sandwiches`
- **Version**: `0.1.2-mc26.4`
- **JAR**: `farmers_sandwiches-0.1.2-mc26.4.jar` (`255963` B, SHA-256 `79D49A3AC094CCF26552DCD6DAE5CF03E4E5C070DF2E620C838AF6EF75B7184C`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Farmer's Sandwiches (`farmers_sandwiches`) 0.1.2 — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source**: CurseForge `1527587` file `8209287` (`farmers_sandwiches-0.1.2-neoforge-1.21.1.jar`, 1.21.1 NeoForge)
- **Output JAR**: `out/jars_r4/farmers_sandwiches-0.1.2-mc26.4.jar` (255,963 B, 90 classes, `max_major=69`)
- **SHA-256**: `79D49A3AC094CCF26552DCD6DAE5CF03E4E5C070DF2E620C838AF6EF75B7184C`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`), Native Vulkan
- **Verification**: `verify_jar.py --skip-links`: `PASS (90 classes, max_major=69, errors=0, warnings=0)`; `0` GL/GLFW/`GlStateManager`, `bad_png=0`, `non_mod4_atlas=0` (logo only), `oob_uv=0`, `bad_json=0`, `missing_item_defs=0`, `en_us.json` 96 keys / 0 missing.

## Changes
- **Java / API**: Simplified `FarmersSandwichesMod` (removed unused MCreator `playBidirectional` networking boilerplate); migrated `FarmersSandwichesModItems` to `REGISTRY.registerItem` with `JAR` declared first so all 22 jam/sauce items safely set `.craftRemainder(FarmersSandwichesModItems.JAR.get())` (replacing removed `hasCraftingRemainingItem`/`getCraftingRemainingItem`); migrated all 71 items to `Item(Properties)` constructors, 5-arg `appendHoverText(TooltipDisplay, Consumer<Component>)`, `player.drop(..., Prediction.SERVER_ONLY)`, and removed `@OnlyIn(Dist.CLIENT)`; `MobEffects.JUMP` -> `MobEffects.JUMP_BOOST`; replaced legacy `CommandSourceStack` effect commands in `AltBurgerFinishUsingProcedure`, `BurgerFinishUsingProcedure`, `DandelionJamSandwichFinishUsingProcedure`, and `GoldenToastFinishUsingProcedure` with direct `BuiltInRegistries.MOB_EFFECT.get(...)` application.
- **Metadata / Data / Assets**: `META-INF/neoforge.mods.toml` bumped (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`); `pack.mcmeta` `[104,0]..[129,0]`; flattened 133 recipes; fixed 45 `minecraft:recipe_unlocked` advancement triggers (`"recipe"` -> `"recipes": [...]`); added 71 `assets/farmers_sandwiches/items/*.json` definitions.
