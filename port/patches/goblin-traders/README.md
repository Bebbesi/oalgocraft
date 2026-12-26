# Goblin Traders: MC 26.4 port

- **Slug:** `goblin-traders`
- **Upstream repository:** `https://github.com/MrCrayfish/GoblinTraders`
- **Branch / commit:** `multiloader/26.2` @ `2a71ff5f2f0d80b7e0e71c9533a99827c1b92765`
- **Licence (LICENSE file at that commit):** MIT License (`Copyright (c) 2023 MrCrayfish`)
- **Mod id / version:** `goblintraders` / `1.12.0`
- **Dependencies:** `framework` (`[0.14.6,)`, required — LGPLv2.1, see build note below)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `goblintraders-neoforge-1.12.0+26.4.jar` (`499504` bytes, SHA-256 `bca16066ca8ec4b1c9bd27896284175420360abfb04d11385a23c1465908e4f7`)

## Prerequisite dependency note (`framework`)

Goblin Traders requires MrCrayfish's **Framework** (`framework >= 0.14.6`). Upstream has `https://github.com/MrCrayfish/Framework` branch `multiloader/26.4` @ `4d6d625acccd39c30cd55814f37900ecd51bad80` (`LGPLv2.1`, `0.14.6+26.4`). To build it against NeoForge `26.4.0.32-beta` (instead of upstream's `26.4.0.4-beta`), `NeoForgeRegistrationHelper.createMenuTypeWithData` needs the single change from removed `IContainerFactory` to `IMenuTypeExtension.create(...)`. Both `framework-common-0.14.6+26.4` and `framework-neoforge-0.14.6+26.4` were built and placed in Maven Local for this build (`framework-neoforge-0.14.6+26.4.jar`: `check_jar.py: OK`, `281 classes, max major 69, 374 entries`). Because Framework's `neoforge.mods.toml` enforces `neoforge [26.4.0.32-beta,)` and `minecraft [26.4,)`, this built jar is also required at runtime.

## Changes

- Build / metadata (`build.gradle`, `gradle.properties`, `settings.gradle`, `buildSrc/src/main/groovy/multiloader-common.gradle`, `neoforge/src/main/resources/META-INF/neoforge.mods.toml`, `common/src/main/resources/goblintraders.common.mixins.json`, `common/src/main/resources/pack.mcmeta`):
  - ModDevGradle `2.0.141` -> `2.0.150`; MC `26.4`, NeoForm `26.4-1`, NeoForge `26.4.0.32-beta`, Framework `0.14.6`; added `mavenLocal()` repository; disabled Fabric module in `settings.gradle`.
  - Set `neoforge.mods.toml` dependency ranges to `minecraft [26.4,26.5)` and `neoforge [26.4,)`, `framework [0.14.6,)`.
  - Bumped mixin `compatibilityLevel` to `JAVA_25` and `pack.mcmeta` to `pack_format: 104`, `min_format: 104`, `max_format: 129`.
- `common` code:
  - `AbstractGoblinEntity`: `tradeSet.getTrades()` -> `tradeSet.trades()`; removed `updateSwingTime()` (handled by `LivingEntity.swingState.tick()` in `super.baseTick()`).
  - `ModItems`: `Item.Properties.spawnEgg(...)` -> `spawns(...)`.
  - `GoblinTraderRenderer`: `getAttackAnim` -> `getSwingAnimation`; `PoseStack.mulPose(Axis.*.rotationDegrees(...))` -> `PoseStack.rotateDegrees(Axis.*, ...)`.
  - `AttackRevengeTargetGoal`: `swing(InteractionHand.MAIN_HAND)` -> `swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT)`.
  - `FirePanicGoal`: replaced removed `BlockPos.findClosestMatch(...)` with a `BlockPos.betweenClosed(...)` loop keeping closest-distance semantics and immutable positions.
  - `TradeWithPlayerGoal`: `hurtMarked` -> `needsSync`.
  - `IncreaseDurabilityFunction`: `LootItemConditionalFunction` constructor updated to `Optional<Holder<LootItemCondition>>` + added `validateCustom(ValidationContext)`.
  - `GoblinTradeSets`, `GoblinTrades`, `GoblinLootTableProvider`, `RegistriesProvider`: migrated to MC 26.4 `ContextIntProviders` / `ContextFloatProviders`, `VillagerTrade.builder(...)`, `DataComponents.ATTACK_ANIMATION`, `ExplorationMapFunction.makeExplorationMap(HolderSet<Structure>)`, `Holder.direct(...)` modifiers, and `LootTableProvider` as a `SingleRegistryBootstrap<LootTable>` (`EntityLootSubProvider` using `LootTableSubProvider.Context` and overriding `generate()` + `getKnownEntityTypes()` without `@Override` so `:common` compiles against NeoForm).
- `neoforge` code:
  - `ClientHandler`: moved trade set, villager trade, and loot table bootstrapping to `GatherDataRegistryEntriesEvent`; updated `GatherDataEvent.Client` providers to use `event.registries()` and `output -> ...`; replaced removed `EntityRenderersEvent.RegisterRenderers` and `RegisterMenuScreensEvent` with `RegisterEvent` on `ClientRegistries.ENTITY_RENDERER` and `ClientRegistries.MENU_SCREEN`.

## Removed or degraded

- None removed by this port (all 2 entities, 2 spawn eggs, 10 trade sets, 132 villager trades, 10 trade tags, 2 loot tables, custom loot function, AI goals, spawner `SavedData`, config, and mixins are preserved).
- Pre-existing upstream note (left untouched): `GoblinMerchantOffer(MerchantOffer)` passes `offer.getDemand()` and `offer.getXp()` in swapped order relative to `MerchantOffer`'s constructor (`xp`, `priceMultiplier`, `demand`), and `ModPotions` / `ModStats.init()` comments in upstream `multiloader/26.2` are unchanged.
- Note: `:neoforge:runData` generates 158 JSON files into `neoforge/src/generated/resources` (along with 4 `.cache/*` hash files). Run `:neoforge:runData` and `:neoforge:build` as two separate Gradle invocations (matching upstream `.github/workflows/build.yml`) so the generated resources are packaged into the jar.

## Build and checks

- `:neoforge:runData`: successful (FML 13.0.0 booted `framework 0.14.6`, `goblintraders 1.12.0`, `minecraft 26.4`, `neoforge 26.4.0.32-beta` cleanly; generated 158 files in `1122 ms`: 2 loot tables, 10 trade sets, 132 villager trades, 10 `villager_trade` tags, 2 `assets/goblintraders/items/*.json`, 2 `assets/goblintraders/models/item/*.json`).
- `:neoforge:build`: successful (`BUILD SUCCESSFUL in 16s`; no test suite in repo).
- `check_jar.py`: `OK` (`mod goblintraders 1.12.0 | license MIT`, `dep neoforge required [26.4,)`, `dep minecraft required [26.4,26.5)`, `dep framework required [0.14.6,)`, `59 classes, max major 69, 310 entries`).
- Static verification: verified `AbstractContainerMenuMixin` (`menuType` field + `<init>`), `MerchantResultSlotMixin` (`merchant` field + `onTake` `awardStat`), and both `AbstractGoblinEntity` `ReflectedMethod` targets (`addOffersFromItemListings`, `addOffersFromItemListingsWithoutDuplicates`) against MC 26.4 sources; zero OpenGL/GLFW/GlStateManager/Fabric API references; all JSONs validated by `check_jar.py`.
- Not tested in game.
