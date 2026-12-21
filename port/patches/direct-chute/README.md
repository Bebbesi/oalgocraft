# Create: Direct Chute (`direct_chute`) — MC 26.4 NeoForge Port

- **Modrinth slug:** `direct-chute`
- **Mod ID:** `direct_chute`
- **License:** MIT
- **Upstream repository:** `https://github.com/LIUKRAST/CreateDirectChute`
- **Upstream base commit:** `18930cd` (1.21.1 NeoForge `1.1.2`)
- **Target version:** `1.1.2-26.4` for Minecraft `26.4` / NeoForge `26.4.0.32-beta` / JDK 25

## Summary of Changes

- Updated `build.gradle` (`net.neoforged.moddev` `2.0.150`, Java 25, removed Parchment, resolved Create 26.4 stack via `OALGO_PORT_JARS` env var) and `gradle.properties` (`26.4` / `26.4.0.32-beta` / `1.1.2-26.4`).
- Removed unused empty `direct_chute.mixins.json` reference and unnecessary `constants_manager` JiJ dependency from `neoforge.mods.toml` and `DirectChute` (`MOD_ID = "direct_chute"`).
- Migrated item transfer capabilities from legacy `Capabilities.ItemHandler.BLOCK` / `IItemHandler` to NeoForge 26.4 Transfer API (`Capabilities.Item.BLOCK`, `ResourceHandler<ItemResource>`, `CombinedResourceHandler`, `ResourceHandlerUtil.move` with `Transaction.openRoot()`).
- Updated `DirectChuteBlock`, `DirectChuteBlockEntity`, `DirectChuteItem`, `DirectChuteBlocks`, `DirectChuteItems`, and `DirectChuteBlockEntityTypes` to MC 26.4 APIs (`EnumProperty<Direction>`, `level.isClientSide()`, `InteractionResult useItemOn`, `affectNeighborsAfterRemoval`, `Orientation` in `neighborChanged`, 8-arg `updateShape`, `SoundEvents.NETHERITE_BLOCK.hitSound()`, `BlockBehaviour.Properties.setId`, `DeferredRegister.Items.registerItem`, `new BlockEntityType<>(...)`, `ModConfig.Type.SYNCED`, `DeferredHolder.key()`).
- Replaced `BaseConfigScreen` with NeoForge built-in `ConfigurationScreen::new` in `DirectChuteClient`.
- Updated `data/minecraft/recipe/direct_chute.json` to MC 26.4 bare-string ingredient format and added `assets/direct_chute/items/direct_chute.json`.

## Verification

- Bytecode scan: `0/0/0/0/0 GL11=0` (zero OpenGL/GLFW/GlStateManager/blaze3d.opengl/LWJGL references).
- ASM `VerifyJars`: `12` classes, `64` methods, `fail=0`, `testzip=None`, `sigs=0`.
- Isolated headless NeoForge `26.4.0.32-beta` boot with `create-26.4-6.0.11.jar`: `Done (0.488s)!`, `0` mod/recipe errors.
- Registered items: `1` (`direct_chute:direct_chute`) — requires `ages.json` mapping before live deployment.
