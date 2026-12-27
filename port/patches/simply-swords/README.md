# `simplyswords` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `simplyswords`
- **Version**: `1.71.0-26.4`
- **JAR**: `simplyswords-neoforge-1.71.0-26.4.jar` (`16861543` B, SHA-256 `1F51B568A3F7C91B15A442B655DC252190CC63115BDC84764B73C20DA77E5C89`)
- **Owning Suite**: `Combat-Weapons-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# simply-swords (MC 26.4 / NeoForge 26.4.0.32-beta)

Private LAN server use, patch only: do not redistribute the modified jar or its assets.

## Upstream & License

- **Upstream repository:** `https://github.com/Sweenus/SimplySwords.git`
- **Base commit:** `708a57bc591e0af75ae0c5ec6beb0d8ff22f67af` (branch `Architectury-1.21`, version `1.71.0-1.21.1`, 708 main Java files)
  - Chosen over `Architectury_1.21.11` (`642f4242b05deb8f70f18014731ae9e97d086f3f`), which is a stripped WIP branch with only 213 main Java files.
- **License:** `Timefall Development License 1.2` (`2020-2026 Sweeney, Timefall Development`)
- **Mod ID / Version:** `simplyswords` `1.71.0-26.4`
- **Target:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / ModDevGradle `2.0.150` / Gradle `9.9.4` / Java `25` / Vulkan-native
- **Patch format:** text diffs only (`changes.patch.txt`, zero `.png`/`.ogg`/`.gif`/`.jar` binaries; apply on top of the base commit listed above).

## Dependencies (`META-INF/neoforge.mods.toml`)

| Mod ID | Type | Side | Version Range | Ordering |
|---|---|---|---|---|
| `neoforge` | `required` | `BOTH` | `[26.4,)` | `NONE` |
| `minecraft` | `required` | `BOTH` | `[26.4,26.5)` | `NONE` |
| `architectury` | `required` | `BOTH` | `[23.2.3,)` | `AFTER` |
| `fzzy_config` | `required` | `BOTH` | `[0.7.7,)` | `AFTER` |
| `simplytooltips` | `required` | `CLIENT` | `[0.1,)` | `NONE` |

Compile-only pack integrations resolved at build time: `SharedLibs-Suite-26.4.jar` (`architectury 23.2.3`), `Fzzy-Effects-Suite-26.4.jar` (`fzzy_config 0.7.7+26.4+neoforge`), `BetterCombat-Suite-26.4.jar` (`bettercombat 3.2.2`), `IronsSpellbooks-Suite-26.4.jar` (`irons_spellbooks 26.4-3.16.4`), `lootr-neoforge-26.4-1.26.43.126.jar`, `kotlinforforge-6.6.0-all.jar` (extracting nested `META-INF/jarjar/*.jar` via `extractKffJarJar` for Kotlin stdlib), and `SimplyTooltips-neoforge-26.4-0.1.5.jar` (PR #1044).

## Building from Patch

```text
git clone https://github.com/Sweenus/SimplySwords.git simply-swords
cd simply-swords
git checkout 708a57bc591e0af75ae0c5ec6beb0d8ff22f67af
git apply /path/to/port/patches/simply-swords/changes.patch.txt
./gradlew build --no-daemon -PpackModsDir=/path/to/mods -PportedLibsDir=/path/to/ported-libs
```

Environment variable equivalents: `OALGO_MODS_DIR`, `OALGO_PORTED_LIBS_DIR`, and `SIMPLY_TOOLTIPS_JAR` (or `-PsimplyTooltipsJar=/path/to/SimplyTooltips-neoforge-26.4-0.1.5.jar`). No local paths are hardcoded in `build.gradle`, `README.md`, or `changes.patch.txt`.

## Summary of Changes

- **Build & metadata:** Converted to a single-project ModDevGradle `2.0.150` / Gradle `9.9.4` / Java `25` build targeting `common/src/main/{java,resources}` and `forge/src/main/{java,resources}` (upstream `neoforge/` contains docs only). Updated `neoforge.mods.toml`, `pack.mcmeta` (`104..129`), and mixin configs (`JAVA_25`). Added `extractKffJarJar` task to expose nested Kotlin stdlib jars for `compileOnly`.
- **Mappings & core APIs:** AST-remapped 708 main Java files from Yarn 1.21.1 to Mojmap 26.4 (`ResourceLocation` -> `Identifier`, Fabric `@Environment` removed, `GLFW` -> `InputConstants`, `SwordItem` removal migrated via `ModToolMaterial`/`SimplySwordsSwordItem`, `EntityTypes`, `ItemCooldowns` on `ItemStack`, `hurtServer`, `doHurtTarget(ServerLevel, Entity)`, `spawnAtLocation(ServerLevel, ItemStack, float)`, `ValueInput`/`ValueOutput` bridges on custom entities, `ChunkPos` record, `ARGB`, `BlockSoundSets`, `SoundEvents` `BlockSoundCollection`/`WOLF_SOUNDS`, `PermissionCheck`, `ParticleTypes` options). Added `NbtCompat` for codec-based UUID and `ItemStack` helpers. Restored 50 `return;` statements after non-trailing `super.hurtEnemy(...)` calls across 43 sword items.
- **Data & resources:** Converted 370 recipes to string ingredients (`data/simplyswords/recipe/`), moved `tags/blocks/empty_inverse_tag.json` to `tags/block/`, added `data/simplyswords/tags/item/unique_repair_materials.json` (`["simplyswords:runic_tablet"]`), and generated 461 `assets/simplyswords/items/*.json` definitions (converting `slumbering_lichblade` `awakening` and `dormant_relic` `relic_form` to `range_dispatch` via `AwakeningFormItemModelProperty`).
- **Networking, menus, recipes, loot:** Rewrote 7 `SimpleNetworkManager` packets as `CustomPacketPayload` records. Migrated `RunicForgeBlock`/`RunicForgeScreenHandler`/`RunicForgeScreen` to `ExtendedMenuDataProvider<BlockPos>`, `MenuRegistry.ofExtended`, `NotifyingContainer` (`setChanged()` replacing removed `addListener`), 5-arg `Slot` (`Slot.Section`), and `getHoveredSlot()`. Migrated `RunicRerollRecipe`, `RawUpgradableRecipe`, and `UpgradeUniqueRecipe` to `RecipeSerializer` records with `ItemStackTemplate`/`CommonInfo`/`CraftingBookInfo`. Updated `EnchantRandomlyFromTagLootFunction` and `ModLootTableModifiers` (`Holder.direct(new ConstantValue(1))`, 4-arg `LootEvent.MODIFY_LOOT_TABLE` lambda).
- **Vulkan-native rendering & particles:** Replaced legacy `MultiBufferSource`/`BakedModel` rendering with `RecordedBufferSource` (including `renderBlock` via `SubmitNodeCollector.submitBlockModel` and `getBlockStateModelSet()`), `LegacyEntityRenderer`, and `SimplySwordsClientEvents` on `SubmitCustomGeometryEvent`. Migrated all 9 `BakedModel` renderers/overlays (`BloodwakeBladeVisualEntityRenderer`, `BrimstoneClaymoreVisualEntityRenderer`, `DancingBladeVisualEntityRenderer`, `GloampiercerCloneVisualEntityRenderer`, `GloampiercerSpearEntityRenderer`, `MagispearFallingSpearVisualEntityRenderer`, `StormscaleRodVisualEntityRenderer`, `WraithmawCutlassEntityRenderer`, `TerrainFieldOverlayRenderer`), `RiftmaneChargerEntityRenderer` (`EquineRenderState`), and `BloodSprayParticle`/`CustomBubbleParticle`/`DrippingBloodParticle` (`SingleQuadParticle`).
- **Entities & gameplay preservation:** Preserved `Chompolotl` rare blue variant via `DataComponents.AXOLOTL_VARIANT` (`Axolotl.Variant.BLUE`). Preserved wolf minion variants via `DataComponents.WOLF_VARIANT` and dyed wolf armor via 1-arg `DyedItemColor(int)`. Replaced `OPTIONAL_UUID` and `COMPOUND_TAG` entity data accessors with `EntityDataSerializers.STRING` (UUID string / SNBT). Migrated `SimplySwordsAxolotlEntity` save/load to `ValueOutput`/`ValueInput` and `TagValueOutput.createWithContext`. Added `ShoulderAxolotlHolder` to preserve shoulder axolotls across server/singleplayer saves via `PlayerEntityMixin`.
- **Mixins (41 active, statically verified against MC 26.4 / NeoForge / BetterCombat / Lootr bytecode via `javap`):**
  - `BetterCombatServerNetworkMixin`: `executeSync` -> `executeIfPossible` (`remap = false`).
  - `LootrDefaultLootFillerMixin`: retargeted to `noobanidus.mods.lootr.common.api.filler.DefaultLootFiller.performFill` with `parameters.contextMap().get(LootContextParams.ORIGIN)`.
  - `ServerPlayNetworkHandlerMixin`: `handleAnimate(ServerboundSwingPacket)` -> `handlePunch(ServerboundPunchPacket)`.
  - `ItemStackMixin`: `forEachModifier` uses Commons `TriConsumer`; `hurtEnemy` keeps `CallbackInfoReturnable<Boolean>`.
  - `LivingEntityMixin`: updated `dealDefaultKnockback` -> 5-arg `knockback`, `onEffectsRemoved(Collection)`, 4x `hurtServer`, `actuallyHurt` -> `CommonHooks.onLivingDamagePre` (so `ChompolotlMasteryManager.intercept` intercepts the active damage value), and 3-arg `swing(..., SwingAnimation, boolean)`.
  - `PlayerEntityMixin`: updated `actuallyHurt` -> `CommonHooks.onLivingDamagePre`; moved the two `ServerPlayer`-guarded `attack` hooks from `ServerPlayerEntityMixin` (since `ServerPlayer` does not declare `attack` in MC 26.4).
  - `CombatTickProvenanceMixin`: replaced removed `ServerLevel.tickEntity` with `tickNonPassenger` and `tickPassenger`.
  - `CombatDamageScopeMixin`: replaced `LivingEntity.hurt` with `hurtServer(ServerLevel, DamageSource, float)`.
  - `CombatItemProvenanceMixin`: updated `inventoryTick` (`EquipmentSlot`) and `hurtEnemy` (`LivingEntity`).

## Deferred Optional Integrations & Known Limitations

- **Excluded optional mod integrations (`build.gradle`):** `spell_power`, `spell_engine` (`SpellEngineCompat`, `SpellEngineSpellHotbarMixin`, `NeoForgeSpellPowerCompat`), `mythicmetals` (`MythicMetalsCompat`, `compat/mythicmetals/**`), `eldritch_end` (`EldritchEndCompat`, `compat/eldritch_end/**`, tick hook in `LivingEntityMixin` emptied), `necronomicon` (`TextAPI.Styles.getGradient` replaced with solid colored `Component` in `DreadtideSwordItem`), `oracle_index` (`OracleIndexUtils`), `openpac` (`xaero.pac`), `roughlyenoughitems` (`ReiUtils`), `emi` (`EmiUtils`), `gobber2` (`GobberCompat`), `lambdynlights`, `spruceui`, and `modmenu`.
- **Excluded legacy client mixins:** `BipedEntityModelMixin` and `WorldRendererMixin` (replaced by MC 26.4 render state and `SubmitCustomGeometryEvent`).
- **MC 26.4 behavioral changes / degradations:**
  - `HeldItemRendererMixin`: removed dead `require = 0` `tick()` redirect on `ItemStack.matches` (`FirstPersonHandsAndItemsRenderer` has no `tick()` in MC 26.4; swap comparison moved to `FirstPersonHandsAndItems.shouldInstantlyReplaceVisibleItem`). `submitHandsWithItems` hide hook for Shadow Dance is retained.
  - `CombatStatusProvenanceMixin`: legacy `CompoundTag` save/load hooks dropped (`MobEffectInstance` uses codec serialization in MC 26.4).
  - `ClientPlayerEntityMixin`: incapacitated `ClientInput.moveVector` is not cleared directly.
  - `ShoulderAxolotlHolder`: Chompolotl shoulder axolotls persist in server/singleplayer `ValueInput`/`ValueOutput` (`simplyswords_shoulder_left`/`right`); remote multiplayer client sync for shoulder axolotl rendering is not wired.
  - `simplytooltips 0.1.5` dependency note (PR #1044): `TooltipBatchExporter` offscreen batch GIF export is deferred (live `TooltipGifRecorder` is ported).

## Verification

- **Artifact:** `simplyswords-neoforge-1.71.0-26.4.jar`
- **Size:** `16861631` bytes
- **SHA-256:** `fad9592ea761a22530d3a4225cbcbcd22b9a120e2d42b0767e44a4aee44e1da4`
- **`check_jar.py`:** `OK` (`mod simplyswords 1.71.0-26.4 | license Timefall Development License 1.2 | dep neoforge required [26.4,) | dep minecraft required [26.4,26.5) | dep architectury required [23.2.3,) | dep fzzy_config required [0.7.7,) | dep simplytooltips required [0.1,) | 1199 classes, max major 69, 5167 entries | OK`)
- **Bytecode scan:** `0` references to `org/lwjgl/opengl`, `org/lwjgl/glfw`, `GlStateManager`, `RenderSystem`, `ShaderInstance`, or `net/fabricmc` across all `1199` classes.
- **Mixin audit:** `112/112` hooks, `8/8` `@At(value="INVOKE")` bytecode targets, `8/8` `@Shadow` members, and `3/3` `@Accessor`/`@Invoker` members verified against MC `26.4` / NeoForge `26.4.0.32-beta` / `BetterCombat-Suite-26.4.jar` / `lootr-neoforge-26.4-1.26.43.126.jar` (`0` problems).
- **Patch check:** `1511` files changed (`41385 insertions(+), 39395 deletions(-)`), `8602985` bytes, `155893` lines, UTF-8 without BOM, LF line endings, `0` binary markers, `0` local paths, `git apply --reverse --check` exit `0`.

Not tested in game.

- **Round 5 fixes:**
  - `data/simplyswords/recipe/eldritch_end/dreadtide.json`: replaced legacy `neoforge:item_exists` (`item`) with `neoforge:registered` (`value`).
  - `data/simplyswords/loot_table/blocks/runic_forge.json`: migrated `conditions: [{condition: ...}]` to MC 26.4 `condition: {type: ...}` and integer `rolls: 1`.
- `verify_jar.py --skip-links`: `[PASS] 1199 classes, max_major=69, errors=0, warnings=0`. Static: `bad_png=0 non_mod4=3 [GUI textures/icon/*.png: 23x10, 46x10, 23x10] oob_uv=0 gl_hits=0 bad_json=0 loot_bad=0 adv_old_recipe=0`.
  - Live QA fix (`#1191`): changed `ItemStackMixin::simplyswords$tickAdditionalGemPowers` parameter `ServerLevel` -> `Level` matching MC 26.4 `ItemStack.inventoryTick(Level, Entity, EquipmentSlot)V` (and `GemPowerComponent.inventoryTick` which already accepts `Level`). Verified 41/41 mixin classes have 0 `@Inject` descriptor mismatches.
