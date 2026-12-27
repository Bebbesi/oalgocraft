# `eggdelight` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `eggdelight`
- **Version**: `1.2-mc26.4`
- **JAR**: `eggdelight-1.2-mc26.4.jar` (`622197` B, SHA-256 `5043B0D58586AB25E658666B0757F71A28CADEA775CBEDEA62701EC2BEB6F344`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# EggDelight (`eggdelight`) 1.2 — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source**: CurseForge `927250` file `5953970` (`EggDelight-v1.2-1.21.1.jar`, 1.21.1 NeoForge)
- **Output JAR**: `out/jars_r4/eggdelight-1.2-mc26.4.jar` (623,385 B, 124 classes, `max_major=69`)
- **SHA-256**: `D11D0B9396A54AC5A89455BEA6483584DC4370A05E1FEB1F86093A65306408B2`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`), Native Vulkan
- **Verification**: `verify_jar.py --skip-links`: `PASS (124 classes, max_major=69, errors=0, warnings=0)`; `0` GL/GLFW/`GlStateManager`, `bad_png=0`, `non_mod4_atlas=0` (logo only), `oob_uv=0`, `bad_json=0`, `missing_item_defs=0`, `en_us.json` 59 keys / 0 missing.

## Changes
- **Java / API**: Simplified `EggdelightMod` (removed unused MCreator networking boilerplate); migrated all 26 blocks to `Block(Properties)` (`BLOCKS.registerBlock`), `EnumProperty<Direction>`, `BlockSoundSets`, `Fluids.WATER.getSource()`, 1-arg `propagatesSkylightDown`, 8-arg `updateShape`, `Orientation` `neighborChanged`, removed `Block.appendHoverText` and `getLightBlock`; migrated all 25 items to `Item(Properties)` (`ITEMS.registerItem`), 5-arg `appendHoverText(TooltipDisplay, Consumer<Component>)`, removed `@OnlyIn(Dist.CLIENT)`; migrated `BoiledEggItem` from `InteractionResultHolder` to `InteractionResult`; replaced `ItemHandlerHelper.giveItemToPlayer` with `Inventory.add` + `Prediction.SERVER_ONLY` drop; migrated `SwingAnimation.DEFAULT`, `clearOrCountMatchingItems(..., false, ...)`, `GameProfile.id()`, `sendOverlayMessage`, `BuiltInRegistries.*.getValue(...)`, `MobEffects.DAMAGE_BOOST` -> `STRENGTH`; fixed `Â§` mojibake in `OmuriceItem` and applied `farmersdelight:comfort` directly via `BuiltInRegistries.MOB_EFFECT.get(...)`.
- **Metadata / Data / Assets**: Removed legacy Forge `META-INF/mods.toml`; bumped `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`); `pack.mcmeta` `[104,0]..[129,0]`; merged legacy `data/eggdelight/recipes/` -> `recipe/`, flattened 17 recipes (including `result.item` -> `result.id`), normalized 2 advancements; added 51 `assets/eggdelight/items/*.json` definitions.
