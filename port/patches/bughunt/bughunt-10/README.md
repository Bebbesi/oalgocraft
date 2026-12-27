# Combat-Weapons-R5-Suite Bug Hunt, Fix & Java 25 Optimization (`bughunt-10`)

- **Suite:** `Combat-Weapons-R5-Suite-26.4.jar` (all 8 constituent JARs in `out/jars_r5/`)
- **Target Runtime:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Temurin JDK `25.0.5.1` (`--release 25`, `major=69`) / Native Vulkan `RenderPearl` (`0` GL)
- **Staged Output:** `124` replace entries (`112` `.class` + `12` `.json`) and `2` delete entries strictly isolated under `out/patches/bughunt/bughunt-10/`
- **Manifest:** `out/patches/bughunt/bughunt-10/patch_manifest.json`

## Summary of Fixes & Optimizations by Mod

### 1. `spartanshields-neoforge-3.2.3+26.4.jar` (9 `.class`, 2 `.json`)
- **Restored MC 26.4 blocking (`ShieldBaseItem`):** Attached `DataComponents.BLOCKS_ATTACKS`, `BANNER_PATTERNS`, `BREAK_SOUND`, and `equippableUnswappable(OFFHAND)` — previously none of SpartanShields' ~60 shields could block or trigger shield bash.
- **Fixed shield block hooks (`CommonEventHandler`):** Switched from `LivingDamageEvent.Pre` (skipped on 100%-blocked hits and misfired on rear hits) to `LivingShieldBlockEvent`, restoring Spikes, Payback, Silver Shield undead thorns, BlockEffectShield mob effects, and FEPoweredShield energy drain.
- **Fixed FE powered shields & server safety (`FEPoweredShieldItem`, `ClientHelper`, `SpartanShieldsNeoForge`):** Checked `getFEStored > 0` before `startUsingItem`, applied `Config.damageToFEMultiplier`, stopped using on drain, moved client sound/locale off common class (`0` `net/minecraft/client/` refs), and guarded `ItemAccess.forStack` against `ItemStack.EMPTY`.
- **Fixed shield bash & tooltips (`ShieldBashPacket`, `ClientEventHandler`):** Added server-side reach/self-bash validation, preserved Payback NBT across Tower Shield sweep targets, aborted sweep on shield break / drained FE, fixed `"NOT BOUND"` tooltip & `tooltip.add(1, ...)` bounds check, and switched to `consumeClick()`.
- **Fixed model warnings:** Added `particle` texture slot to `tower_shield_base.json` and `tower_shield_base_blocking.json`.

### 2. `new_shield_variants-neoforge-26.4-2.2.0.jar` (10 `.class`)
- **Fixed dedicated-server Lithium crash (`ThrownFireCharge`, `ThrownTNT`):** Removed dead client-only `createBodyLayer()` referencing `LayerDefinition`; fixed `ThrownTNT` death particle (`TNT` instead of `FIRE_CHARGE`) and passed thrower as `PrimedTnt` owner.
- **Fixed shield repair exploit & Blaze shield (`ShieldUseInteractions`):** Replaced `setDamageValue(damage - 20)` (which repaired Fire Charge/TNT shields into negative damage) with `hurtAndBreak(20, player, slot)`; prevented Blaze shield from igniting passive mobs; eliminated per-use `AtomicBoolean` + dummy `ItemStack` allocations.
- **Fixed permanent global redstone signal & UUID leak (`NSVShieldItem`, `RedstoneSignalTracker`, `NewShieldVariantsNeoForge`, `SignalGetterMixin`):** Added `releaseUsing()` cleanup, per-dimension refcounted tracking, logout/dimension-change/death/`ServerStopped` cleanup, and a `volatile boolean anyActive` zero-alloc fast path in `SignalGetterMixin`.
- **Fixed Ender/Shulker tick interactions (`ShieldTickInteractions`):** Guarded `lastAttacker` alive/same-level/distance, removed chorus-fruit sound spam on failed teleports, guarded `ServerLevel` cast, and avoided allocating 2 `MobEffectInstance`s every tick.

### 3. `more_bows_and_arrows-neoforge-26.4-4.0.0.jar` (11 `.class`)
- **Fixed arrow duplication & bow enchantments (`TieredArrowItem`, `TieredArrowEntity`):** Preserved `arrowStack` (`DataComponents.INTANGIBLE_PROJECTILE` -> fixes Infinity/Creative/Multishot duplication) and `weaponStack` (`firedFromWeapon` -> restores Power, Punch, Flame, Piercing across all 40 tiered arrows) via a 5-arg constructor (retaining 3-arg compat overload).
- **Fixed bow bonus damage i-frame drop & offhand bows (`CommonAbstractArrowMixin`):** Replaced post-hit `hurtServer()` (dropped during 20-tick `invulnerableTime`) with `@ModifyArg` on `Entity.hurtOrSimulate(..., float)` reading `getWeaponItem()`, eliminating double-dip arrow damage and adding server-side `onHitBlock` guard.
- **Fixed broken arrow effects (`PaperEffectsUtil`, `FireworkUtil`, `ArrowHitsEntityInteractions`, `ArrowHitsBlockInteractions`):** Fixed `nextInt(1, 9)` + missing `addFreshEntity()` for Paper Arrow mobs; fixed inverted `noFireworkExplosionSet` and discarded `ItemStack` in `FireworkUtil` (using MC 26.4 vanilla firework RGB palette); added `ServerLevel` guards, safe Ender Pearl block-hit teleport offset, Bamboo `canSurvive(blockPos.above())`, and `ServerLevel.sendParticles` for `SMOKING`.
- **Renderer optimization (`TieredArrowEntityRenderer`):** Pre-cached `Identifier[] TEXTURE_BY_TIER` for zero per-frame allocations.

### 4. `fantasy_weapons-neoforge-26.4-1.0.jar` (4 `.class`)
- **Fixed cross-mod attribute wipe & per-tick churn (`FWWeaponBasicSwordItem`):** Preserved non-base `ItemAttributeModifiers.Entry` values (Apotheosis/affix compat) with a reference-equality zero-alloc fast path in `inventoryTick`.
- **Fixed live config reload (`FWConfig`):** Registered `ModConfigEvent.Reloading` listener.

### 5. `spartan_weaponry_unofficial-1.0.9-26.4.jar` (6 `.class`, 10 `.json`)
- **Fixed Longbow/Heavy Crossbow enchantment doubling & HUD perf (`LongbowItem`, `HeavyCrossbowItem`):** Removed double Power application and upward-launch Punch hack from `LongbowItem`; restricted manual Power in `HeavyCrossbowItem` to `BoltEntity` only; skipped `OPTIONAL_CODEC.parse` on unloaded crossbows.
- **Fixed Copper Arrow lightning & Bolt knockback/perf (`ArrowBaseEntity`, `BoltEntity`):** Fixed early return blocking plain Copper Arrow lightning and missing `isThundering()` parentheses causing sunny-day lightning; attributed lightning cause to `getOwner()` instead of victim; applied weapon `doKnockback`/`doPostAttackEffectsWithItemSource` on `BoltEntity`; cached `getTexture()` in `ConcurrentHashMap`.
- **Fixed Boomerang bugs (`BoomerangEntity`):** Removed shadowing `isReturning` field (restoring return state, `playerTouch`, and owner immunity), set `isReturning = true` on block bounce, fixed pitch precedence div-by-zero and zero-length velocity NaN, cached Collectorang tag lookup, and guarded client-side `startRiding`.
- **Fixed event bugs (`CommonEventHandler`):** Guarded quiver `itemSlot == -1` IOB, used `ev.getPlayer().level().registryAccess()` on anvil repair (preserving `EXPANSE` ammo), guarded `(ServerPlayer)` cast in `onBrewPotion`, and added server/creative/cancel checks to Simple Handle grass conversion.
- **Added 10 missing block loot tables:** All 9 Spartan wall heads + `stray_wall_skull` (`data/spartan_weaponry_unofficial/loot_table/blocks/*_wall_*.json`).

### 6. `spartantoolkit-26.4-1.6.1-unofficial.jar` (5 `.class`)
- **Fixed attribute rebuild race, missing generic trait attributes & hot-path allocs (`SwordBaseItemMixin`, `ThrowingWeaponItemMixin`):** Added zero-alloc fast path returning `this.modifiers` when static, invoked both generic and melee trait callbacks during dynamic rebuilds, and returned via `cir.setReturnValue(...)` without mutating shared `this.modifiers`.
- **Added type-safety guards & stream removal (`CommonEventHandlerMixin`, `WeaponTraitMixin`, `WeaponItem`):** Guarded `(IBetterWeaponTrait)` / `(WeaponItem)` casts and replaced `Stream` allocations with loops.

### 7. `SimplyTooltips-neoforge-26.4-0.1.5.jar` (15 `.class`)
- **Fixed invisible cooldown text (`TooltipRenderer`):** Changed `COOLDOWN_TEXT_COLOR` from `0xF6A23A` (0 alpha) to `0xFFF6A23A`.
- **Fixed MC 26.4 duplicate attribute headers (`GenericTooltipProvider`, `ApotheosisCompat`):** Matched both MC 26.4 `attribute.name.attack_damage`/`attack_speed` and legacy `generic.*` keys.
- **Fixed reload duplicate listener bug (`TooltipNavigationEvents`):** Guarded `register()` idempotently with `AtomicBoolean`.
- **Hot-path tooltip optimizations (`DrawContextMixin`, `TooltipPainter`):** Zero-alloc native component filtering, 512-entry cap + automatic language-change invalidation on item lookup caches, and cached relative `itemFramePath` offsets.

### 8. `simplyswords-neoforge-1.71.0-26.4.jar` (52 `.class`, 2 deletes)
- **Fixed thrown sword Loyalty/NPE (`ThrownSwordEntity`, `ThrownSpearEntity`):** Assigned `this.stack = stack` in constructor and set `ITEM_STACK` before `LOYALTY` in both constructor and `readAdditionalSaveData`; guarded null `this.stack` in `ThrownSpearEntity`.
- **Fixed 13+ `ServerLevel` static memory leaks (`SimplySwords` + 13 manager classes):** Added `clear(ServerLevel)`/`clearAll()` to `FlameSeedEffect`, `BrimstoneClaymoreAbilityManager`, `CaelestisBreachManager`, `EvocationFangManager`, `FaultlineSunderManager`, `FlamewindVisualManager`, `ImplicitStatusVisualManager`, `LivingEntityAbilityMovementManager`, `StormsEdgeAbilityManager`, `TemporaryWorldLightManager`, `VerdantTrailManager`, `WatcherAbilityManager`, and `WickpiercerMasteryStateManager`, and wired all 13 + `Devourer*` managers into `SERVER_LEVEL_UNLOAD` and `SERVER_STOPPED`.
- **Combat & HUD hot-path optimizations (`PlayerEntityMixin`, `WeaponImplicitRegistry`, `CaelestisBreachVisualEntity`, `InGameHudMixin`):** Skipped per-tick `CompoundTag.copy()` and 40-tick scans when shoulders are empty; fast-pathed `WEAPON_IMPLICIT` component and cached `resolvePathType` with static arrays + `ConcurrentHashMap`; tracked recent client breaches via `WeakReference<Level>` + `gameTime` to skip per-frame AABB + multi-chunk entity scans when no breach is active.
- **Dedicated server safety (`SimplySwordsSwordItem`, `DormantRelicSwordItem`, `SimplySwordsClientAPI`):** Removed direct `net.minecraft.client.Minecraft`/`Screen` refs from common items, routing through `Platform.getEnvironment() == Env.CLIENT && SimplySwordsClientAPI.isAltDown()`.
- **Deleted 2 orphan item assets:** `assets/simplyswords/items/big_handheld.json` and `assets/simplyswords/items/long_handheld.json` (unregistered items causing 4 `TextureSlots$Resolver`/`MaterialBaker` startup warnings).

## BetterCombat 3.2.2 & Mixin Audit
- Audited all 60+ Mixins across all 8 mods against MC 26.4 & BetterCombat `3.2.2` bytecode (`BetterCombat-Suite-26.4.jar`) and all 852 `weapon_attributes` JSONs across `simplyswords` & `spartan_weaponry_unofficial` — all targets and parent refs verified intact.

## Verification
- **`javac --release 25`:** Clean compilation across all 8 mods (`112` `.class` files).
- **`javap -v`:** `112/112` classes `major=69`, `0` GL/GLFW/`GlStateManager`/`blaze3d/opengl`/`net/fabricmc`, `0` `net/minecraft/client/` refs in patched common classes.
- **OW2 ASM 9.11 `CheckClassAdapter` + `java -Xverify:all`:** `112/112` PASS, `0` verification errors.
- **`json.load`:** `12/12` staged `.json` files + `patch_manifest.json` PASS.
- **Orphan inner class check:** `0` orphaned `$*.class` entries across all 8 JARs.
- **`toolchain/verify_jar.py --skip-links` (scratch-spliced copies):** `8/8` PASS (`errors=0, warnings=0`).
