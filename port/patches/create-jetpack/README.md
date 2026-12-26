# create-jetpack (MC 26.4 / NeoForge 26.4.0.32-beta / Kotlin 2.4.21 / Vulkan)

- **Artifact**: `out/jars/create_jetpack-5.2.1-mc26.4.jar` (505,674 bytes)
- **SHA-256**: `BEA66C3032426E4913756BB5C11615A3AC0AD1B81828F86AF792BC011BA34B3A`
- **Mod ID**: `create_jetpack` (bundles ported `flightlib` `4.0.36-mc26.4` in `META-INF/jarjar/` as `ZIP_STORED`)
- **Bytecode**: Kotlin 2.4.21 / `JvmTarget.JVM_25` (class major `69`), 30 `create_jetpack` classes + 60 `flightlib` classes
- **Verification**: `verify_jar.py` **PASS** (`errors=0, warnings=0, check_jar_links.py rc=0: 90 changed classes, 0 new problems`)

## Key Changes — `flightlib` (`work/create-kotlin-flightlib/`)
1. Decompiled nested `META-INF/jarjar/flightlib-1.21.1-neoforge-4.0.36.jar` with Vineflower and cleanly rewrote Kotlin sources for Kotlin 2.4.21 + MC 26.4.
2. `Identifier` replacing `ResourceLocation`; `InputConstants.Type.KEYBOARD` + `InputConstants.KEY_G`/`KEY_H` + `InputConstants.UNKNOWN.value`; `KeyMapping.Category.register(...)`.
3. `ControlSender.kt`: migrated to `player.input.keyPresses.{jump,left,right,forward,backward}()`.
4. `LocalPlayerMixin.java`: updated `aiStep()V` injection target from `Input.jumping:Z` field to `Lnet/minecraft/world/entity/player/Input;jump()Z` (`INVOKE`, `ordinal = 2`, verified right before `tryToStartFallFlying()` in MC 26.4 bytecode).
5. `PlayerMixin.java`: `(Player)(Object)this`, `ForgeDataAttachment` updated to `serialize(KEYS_CODEC.fieldOf("settings"))`.
6. `ForgeNetwork.kt`: `ClientPacketDistributor.sendToServer` / `PacketDistributor.sendToPlayer`; `@JvmStatic` on `register`.
7. `KeyPressedEvent.kt`: `player.sendOverlayMessage(...)`; `ISettingsStorage.kt`: explicit `readVarInt`/`writeVarInt` loop; `CuriosCompat.kt`: clean `ISource.Provider` lambda; `ForgePlatformHelper.kt`: `FMLLoader.getCurrent().isProduction`.
8. `flightlib.mixins.json` & `flightlib.neoforge.mixins.json`: `compatibilityLevel: "JAVA_25"`, client mixin under `"client"`.
9. `neoforge.mods.toml`: `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `kotlinforforge="[6,)"`. `pack.mcmeta`: `[104,0]..[129,0]`.

## Key Changes — `create_jetpack` (`work/create-kotlin-jetpack/`)
1. `ControlsDisplay.kt`: `LayeredDraw.Layer` -> `HudLayer` (`RegisterHudLayersEvent`, `VanillaHudLayers.HOTBAR`), `GuiGraphics` -> `GuiGraphicsExtractor` (`Matrix3x2fStack` `pushMatrix`/`popMatrix`/`scale`, `GuiPipeline.TEXTURED`, removed `RenderSystem.enableBlend/disableBlend`), `mc.options.hideGui` -> `mc.gui.hud.isHidden`, `0xFFFFFFFF.toInt()` / `0xFFBBBBBB.toInt()` opaque alpha text colors, zero-division guard on `maxAir`.
2. `NeoForgeClientEntrypoint.java`: switched abstract `BaseConfigScreen`/`ModConfigScreen` to NeoForge `ConfigurationScreen::new`.
3. `Configs.kt`: `ModConfig.Type.COMMON` -> `LOCAL`.
4. `ServerConfig.kt`: `Identifier`, `enchantment.unwrapKey().map { it.identifier() }`.
5. `SyncConfigMessage.kt`: `Identifier`, explicit `readVarInt`/`writeVarInt` list codecs.
6. `CJContent.kt`: `net.createmod.catnip.api.client.lang.FontHelper`, removed null `defaultCreativeTab` call.
7. `CJBlocks.kt`: removed legacy datagen `blockstate`/`addLayer`, `CopyComponentsFunction.copyComponentsFromBlockEntity(LootContextParams.BLOCK_ENTITY)`, removed `ConstantValue.exactly`.
8. `CJItems.kt`: `net.minecraft.world.item.equipment.ArmorMaterials`, `AllCreativeModeTabs.BASE_CREATIVE_TAB.key()`, removed legacy datagen `model`.
9. `JetpackItem.kt`: `net.minecraft.world.item.equipment.ArmorMaterial` (non-`Holder`), `Identifier`.
10. `CopyComponentsMechanicalCraftingRecipe.kt` & `CJRecipeTypes.kt`: 1-arg `assemble(CraftingInput)`, `RecipeSerializer(CODEC, STREAM_CODEC)` record wrapper.
11. Resources: added 4 `assets/create_jetpack/items/*.json`, flattened all 4 `data/create_jetpack/recipe/*.json` ingredients/keys to flat strings, migrated both `data/create_jetpack/loot_table/blocks/*.json` to MC 26.4 `condition`/`modifier` schema, updated `neoforge.mods.toml` & `pack.mcmeta`, excluded stray `icon.xcf`, bundled `flightlib-4.0.36-mc26.4.jar` (`ZIP_STORED`) in `META-INF/jarjar/`.
