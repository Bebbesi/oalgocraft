# `festive_delight` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `festive_delight`
- **Version**: `2.0.0`
- **JAR**: `festive_delight-2.0.0-mc26.4.jar` (`267489` B, SHA-256 `2E6C98C00D6CCDED0B5A60ED9631FFF57053F39AC4165ED8AD813C5F55062AFE`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Festive Delight (`festive_delight`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Output JAR**: `out/jars_r4/festive_delight-2.0.0-mc26.4.jar` (`267,480` B, `81` classes, `--release 25`, bytecode major `69`)
- **Upstream source**: exact 1.21.1 NeoForge `festive_delight-2.0.0-neoforge-1.21.1.jar` (Modrinth `AsUUCoXX`)
- **Suite target**: `FarmersDelight-Suite-26.4.jar`
- **Verify**: `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` OpenGL/GLFW/`GlStateManager`, `0` non-mod4 PNGs, `0` OOB UVs.

## Key Changes
1. **Metadata & Data Packs**: Updated `neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`), removed unused dead `festive_delight.mixins.json` (referenced nonexistent class `net.mcreator.festivedelight.mixins.FestiveDelightModRepairItemRecipeMixin`), renamed plural data folders (`recipes/` -> `recipe/`, `tags/blocks/` -> `tags/block/`, `tags/items/` -> `tags/item/`, `worldgen/configured_feature/` -> `worldgen/feature/`), flattened 8 remaining legacy recipe JSONs, fixed worldgen BlockState schema, generated missing `items/*.json`.
2. **MC 26.4 APIs**:
   - `FestiveDelightMod`: replaced `Tuple` with `AbstractMap.SimpleEntry`, removed empty `playBidirectional` registration loop.
   - `RollingPinItem`: migrated removed `SwordItem`/`Tier` to `Item(properties.sword(ToolMaterial, ...))` using `DeferredRegister.Items.registerItem`.
   - Injected explicit `.setId(ResourceKey)` into all 27 blocks, 26 standalone items, and all `BlockItem`/`DoubleHighBlockItem` wrappers.
   - `SugarGlazeBlock`: updated `updateShape` to MC 26.4 8-arg signature (`ScheduledTickAccess`, `RandomSource`).
   - `HotHeartMobEffect`: updated `applyEffectTick(ServerLevel, LivingEntity, int)`.
   - Across blocks/items/procedures: `UseAnim` -> `ItemUseAnimation`, `MobEffects.MOVEMENT_SLOWDOWN` -> `SLOWNESS`, `PushReaction.DESTROY` -> `POPPED`, `state.getOffset(pos)`, `neighborChanged(..., Orientation, ...)`, `Player.drop(..., Prediction.SERVER_ONLY)`, `displayClientMessage` -> `sendOverlayMessage`/`sendSystemMessage`, `GameProfile.getId()` -> `id()`, `swing(..., SwingAnimation.DEFAULT, true)`, `BuiltInRegistries.SOUND_EVENT.getValue(...)`, removed `ItemHandlerHelper`, 4-arg `clearOrCountMatchingItems`, 5-arg `Item.appendHoverText`, safe `EnumProperty<Direction>` cast in `FestiveChickenPlaceProcedure`.
