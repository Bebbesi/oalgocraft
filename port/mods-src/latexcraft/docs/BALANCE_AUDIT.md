# LatexCraft — Combat, Armor, Weapon, Trap & Synergy Balance Audit

**Scope:** Full quantitative audit of `com.latexcraft.item.armor.*`, `com.latexcraft.item.weapon.*`, `com.latexcraft.entity.*`, `com.latexcraft.block.*`, `com.latexcraft.leash.*`, and `com.latexcraft.combat.*` against Minecraft 26.4 vanilla **Iron**, **Diamond**, and **Netherite** progression.

**Crafting Tier Context:**
- **Latex Tier (`latex_sheet`, `vulcanized_rubber`):** Early-to-mid Overworld processing chain (`latex_tap` -> `latex_vat` -> `vulcanizer`). No Diamonds or Netherite required.
- **Rubber-Steel Tier (`rubber_steel_ingot`):** `vulcanized_rubber` + `iron_ingot` (+ `coal` or `250 mB` liquid latex in Vulcanizer). Intended gameplay power band: **between Diamond and Netherite** (rewarding industrial processing without eclipsing Netherite endgame gear).

---

## 1. Vanilla Reference Baselines

### 1.1 Vanilla Armor Baselines (Full 4-Piece Set)

| Tier | Dur. Mult | Piece Dur. (H / C / L / B) | Defense (H / C / L / B) | Total Def | Toughness (Total) | KB Res (Total) | Enchantability |
|---|---:|---|---:|---:|---:|---:|---:|
| **Iron** | 15 | 165 / 240 / 225 / 195 | 2 / 6 / 5 / 2 | 15 | 0.0 (0.0) | 0.00 (0.00) | 9 |
| **Diamond** | 33 | 363 / 528 / 495 / 429 | 3 / 8 / 6 / 3 | 20 | 2.0 (8.0) | 0.00 (0.00) | 10 |
| **Netherite** | 37 | 407 / 592 / 555 / 481 | 3 / 8 / 6 / 3 | 20 | 3.0 (12.0) | 0.10 (0.40) | 15 |

### 1.2 Vanilla Weapon Baselines

| Weapon | Durability | Attack Dmg | Attack Spd | Raw DPS | Reach | Special |
|---|---:|---:|---:|---:|---:|---|
| **Iron Sword** | 250 | 6.0 | 1.60 | 9.60 | 3.0 | Sweep |
| **Diamond Sword** | 1,561 | 7.0 | 1.60 | 11.20 | 3.0 | Sweep |
| **Netherite Sword** | 2,031 | 8.0 | 1.60 | 12.80 | 3.0 | Sweep, fireproof |
| **Diamond Axe** | 1,561 | 9.0 | 1.00 | 9.00 | 3.0 | 5s shield disable |
| **Netherite Axe** | 2,031 | 10.0 | 1.00 | 10.00 | 3.0 | 5s shield disable |

---

## 2. Armor & Wearables Audit (`com.latexcraft.item.armor.*` & `com.latexcraft.leash.*`)

### 2.1 Armor Materials vs Diamond & Netherite

| Material | Dur. Mult | vs Dia / Neth Dur | Total Def (H/C/L/B) | vs Dia / Neth Def | Total Toughness | vs Dia / Neth Tough | Total KB Res | vs Neth KB Res | Ench | Status |
|---|---:|---|---:|---|---:|---|---:|---:|---:|---|
| **`LATEX`** | 18 | 0.55x / 0.49x | 13 (2/5/4/2) | 0.65x / 0.65x | 2.0 (0.5/pc) | 0.25x / 0.17x | 0.00 | 0.00x | 22 | **OK** (agile utility light set) |
| **`RUBBER_STEEL`** | 35 | 1.06x / 0.95x | 20 (3/8/6/3) | 1.00x / 1.00x | 10.0 (2.5/pc) | 1.25x / 0.83x | 0.32 (0.08/pc; tuned from 0.12 in `#1897`) | 0.80x | 16 | **RESOLVED (`#1897`)** |

### 2.2 Per-Item Wearable Matrix

| Item ID | Slot(s) | Dur. | Def | Tough | KB Res | Special Perks & Active Mechanics | Audit Flag |
|---|---|---:|---:|---:|---:|---|---|
| `gas_mask` | Head / Curios `head` | 198 | 2 (0 in Curio) | 0.5 | 0.00 | Blocks/cleanses Poison, Wither, Nausea, Blindness, Darkness; underwater Water Breathing (`6,000t` filter = 5 min underwater; `-20t` per cleanse) | **OK** |
| `tactical_gas_mask` | Head / Curios `head` | 385 | 3 (0 in Curio; tuned in `#1897`) | 2.5 | 0.08 | `2x` filter (`12,000t`), toggleable Night Vision (`1t/4t` drain), all gas immunities | **RESOLVED (`#1897`)** |
| `latex_catsuit_chest` | Chest | 288 | 5 | 0.5 | 0.00 | `-35%` lightning/pc (`-70%` pair); pair grants `+10%` speed & `+0.04` jump strength | **OK** |
| `latex_catsuit_leggings` | Legs | 270 | 4 | 0.5 | 0.00 | Pairs with chestpiece above | **OK** |
| `latex_harness` | Chest / Curios `body` | 288 | 4 (0 in Curio; `#1897`) | 2.0 (+1.0 in Curio) | 0.15 (+0.08 in Curio) | Collar synergy adds `+1.0` toughness & `+0.15` KB res | **RESOLVED (`#1897`)** |
| `latex_gloves` | Curios `hands` / Offhand | 240 | 0 | 0.0 | 0.00 | `+15%` attack speed (`ADD_MULTIPLIED_BASE`) & `+20%` block break speed (redundant Haste tick removed in `#1897`) | **RESOLVED (`#1897`)** |
| `latex_boots` | Feet / Curios `feet` | 234 | 2 (0 in Curio; `#1897`) | 0.5 | 0.00 | Goo immunity, `+0.45` water movement + water-slide sprint, composed `0.77f * 0.65f ≈ 0.50f` (`-50%` net fall dmg with `LatexCombatSynergyHandler`; `#1897`) | **RESOLVED (`#1897`)** |
| `latex_heels` | Feet / Curios `feet` | 234 | 2 (0 in Curio; `#1897`) | 0.5 | 0.00 | Goo immunity, `+0.08` jump strength, stomp KB in `WearableEvents` + `*1.15f` (`1.725x`) falling precision crit & single `HEEL_CLICK` in `LatexCombatSynergyHandler` (`#1897`) | **RESOLVED (`#1897`)** |
| `latex_collar` | Curios `necklace` / Head / Offhand | 256 | 0 | 0.0 | 0.00 | `6.0`m elastic leash slack; enables Harness synergy | **OK** |
| `reinforced_collar` | Curios `necklace` / Head / Offhand | 1,024 | 0 | 0.0 | 0.00 | `8.0`m elastic leash slack; anti-break durability on snap; enables Harness synergy | **OK** |
| `rubber_steel_helmet` | Head | 385 | 3 | 2.5 | 0.08 | `-20%` electricity/pc; `2+` pcs melee rebound (`0.65..0.95` push, `15t` CD) | **RESOLVED (`#1897`)** |
| `rubber_steel_chestplate` | Chest | 560 | 8 | 2.5 | 0.08 | Same as above | **RESOLVED (`#1897`)** |
| `rubber_steel_leggings` | Legs | 525 | 6 | 2.5 | 0.08 | Same as above | **RESOLVED (`#1897`)** |
| `rubber_steel_boots` | Feet | 455 | 3 | 2.5 | 0.08 | Same as above + full goo trap immunity | **RESOLVED (`#1897`)** |

### 2.3 Curios Maximum Armor Stacking Check (Post-`#1897`)

With optional `curios` installed, Curios overlay slots (`head`, `body`, `feet`) no longer add raw `Attributes.ARMOR` on top of vanilla/Rubber-Steel armor (`#1897`):
- **Total Armor (Netherite 4pc + Curios overlays):** `20` (`100%` of vanilla cap — zero armor-cap power creep)
- **Total Toughness:** `14.0` (`12.0` Netherite + `+1.0` Curios harness + `+1.0` collar synergy)
- **Total KB Resistance:** `0.63` (`0.40` Netherite + `+0.08` Curios harness + `+0.15` collar synergy)

---

## 3. Weapons & Projectile Audit (`com.latexcraft.item.weapon.*` & `com.latexcraft.entity.*`)

| Weapon ID | Dur. | vs Dia / Neth Dur | Base Dmg | Atk Spd | Raw DPS | vs Dia Sword (`11.2`) | vs Neth Sword (`12.8`) | Reach / KB / Cooldowns | Audit Flag |
|---|---:|---|---:|---:|---:|---:|---:|---|---|
| `rubber_steel_blade` | 1,850 | 1.19x / 0.91x | 7.5 *(tuned from 9.0 in `#1899`)* | 1.70 *(from 1.90)* | **12.75** | 1.14x | 1.00x | `3.0` reach, `+0.35` sweep; `60%`/`80%` parry + `3.0` counter + `1.25`/`1.75` rebound (`35t`/`25t` CD) | **RESOLVED (`#1899`)** |
| `rubber_steel_baton` | 1,850 | 1.19x / 0.91x | 5.5 *(tuned from 7.0 in `#1899`)* | 2.10 *(from 2.20)* | **11.55** | 1.03x | 0.90x | `3.0` reach, `+0.6` KB; `4.5`r shockwave (`4.0` dmg, Slow II + Weak I `60t`, `100t` CD) | **RESOLVED (`#1899`)** |
| `rubber_steel_maul` | 1,850 | 1.19x / 0.91x | 10.0 *(tuned from 11.0; up to 22.0 fall)* | 0.90 | **9.00** *(0.90x Neth Axe)* | 0.80x | 0.70x | `3.0` reach, `+1.5` KB, `5s` shield disable; `5.0`r slam (`6–16` dmg + upward bounce + 0 self-dmg; right-click `140t` CD, falling melee gated by `60t` CD + `2` dur in `#1899`) | **RESOLVED (`#1899`)** |
| `latex_whip` | 1,400 | 0.90x / 0.69x | 5.0 *(7.50 goo; 9.38 w/ synergy; tuned in `#1899`)* | 1.80 *(from 2.00)* | **9.00** *(13.50 goo; 16.88 stacked)* | 0.80x *(1.21x / 1.51x)* | 0.70x *(1.05x / 1.32x)* | **`5.5` reach** (`+2.5`), `6.5`r pull (`4.0`/`6.0` dmg, `22t` hit / `14t` miss CD); block goo check respects `GooImmunityHelper` | **RESOLVED (`#1899`)** |
| `goo_sprayer` | 640 | 0.41x / 0.32x | 2.5 *(direct)* | 1.11 (`18t` CD; `#1899`) | **2.78** | 0.25x | 0.22x | Ammo: `latex_goo_ball`; direct Slow III + Oozing (`120t`, `0.35x` damp); block `1.6`r splash Slow II + Oozing (`60t`, respects `GooImmunityHelper`) + `400t` puddle | **RESOLVED (`#1899`)** |

---

## 4. Traps, Functional Blocks & Leash Audit (`com.latexcraft.block.*` & `com.latexcraft.leash.*`)

| Block / System | Duration | Radius / Reach | Damage / Effects / Physics | Counterplay / Limits | Vanilla Reference | Audit Flag |
|---|---|---|---|---|---|---|
| `latex_goo_trap` | Permanent / `400t` (`20s`) temp | `1x1` (`2px` tall) | `0` dmg; Slowness IV (`amp=3`, `-60%`) + Mining Fatigue I (`amp=0`, `-70%` dig speed; tuned from II in `#1896`) for `40t`; `0.25x` horiz / `0.55x` vert snare | 100% bypassed by `latex_boots`, `latex_heels`, `rubber_steel_boots` | Cobweb (`0.25x` / `0.05x`) | **RESOLVED (`#1896`)** |
| `pressure_goo_mine` | Single-use -> `400t` temp puddles | `3x3` (`9` cells, `r=1`) | `0` dmg; elastic pop (`+0.48` Y, `+0.25` horiz) + `3x3` `latex_goo_trap` splat | Sneaking bypasses trigger; goo footwear ignores resulting puddles | Non-destructive utility mine | **OK** |
| `solid_goo_block` | Permanent | `1x1x1` | `0` suffocation, `0.10x` fall dmg (`-90%`), Slowness II (`30t`), `0.35x`/`0.25x` sink (`-0.025` pull, `+0.22` jump escape) | Goo footwear walks on top; jumping escapes | Powder Snow / Honey Block | **OK** |
| `padded_latex_block` | Permanent | `1x1x1` | `-80%` fall damage (`0.20x`), `0.85x` speed & jump | N/A | Hay Bale (`-80%` fall dmg) | **OK** |
| `rubber_block` | Permanent | `1x1x1` | `0` fall dmg, `bounceRestitution = 1.05F` (tuned from `1.15F` in `#1896`) | Sneaking suppresses bounce | Slime Block (`1.00F`, `0` fall dmg) | **RESOLVED (`#1896`)** |
| `rubber_steel_block` & `rubber_steel_grate` | Permanent | `1x1x1` | Hardness `6.0`/`5.0`, Blast Resistance `30.0F`/`24.0F` (tuned from `1200.0F` in `#1896`), `0.75x` fall dmg | Pickaxe required | Iron Block (`5/6`), Obsidian (`50/1200`) | **RESOLVED (`#1896`)** |
| `tether_post` & `latex_leash` | Persistent / opt-in | `6.0`m std / `8.0`m reinf / `24.0`m snap | `0` dmg; damped Hooke spring (`k=0.085`, damping `0.30`, max impulse `0.85`, max speed `2.0`) | Strictly opt-in (`/latexcraft leash allow|trust`), instant `Shift+K` / `/latexcraft leash release` escape, cross-dim/death/logout cleanup | Vanilla Lead (`10`m, mobs only) | **OK** |

---

## 5. Wave-2 Combat Synergies (`com.latexcraft.combat.*`)

Implemented in `LatexCombatInit`, `LatexCombatSynergyHandler`, and pure-Java `CombatSynergyMath`:

| Synergy | Trigger Condition | Exact Pure Formula | Runtime Event & Priority | Audio / Particle Feedback | Combined Interaction Note |
|---|---|---|---|---|---|
| **Whip + Goo Synergy** | Direct hit with `latex_whip` on a Goo-slowed target (inside goo block without immunity, or `Slowness+Oozing`, or `Slowness II+ + Mining Fatigue`) | `damage * 1.25f` (`+25%` snap crit bonus) | `LivingIncomingDamageEvent` (`HIGH`) | `ModSounds.WHIP_CRACK` (`1.32–1.48` pitch) + `ITEM_SLIME` (8) + `CRIT` (4) | Stacks cleanly with `LatexWhipItem.getAttackDamageBonus` (`+50%` -> `1.875x` total). Post-`#1899` (`5.0` base @ `1.8/s`): `9.0` base / `13.5` goo / `16.88` peak combo DPS (`1.32x` Netherite only on active 2-step setup). |
| **Rubber Insulation Set Bonus** | Wearing `>= 3` distinct insulating wearable slot categories (`head`, `chest`, `harness`, `legs`, `feet`, `hands`, `collar`) across armor + Curios + offhand | Lightning/shock: `damage * 0.60f` (`-40%`, global floor `>= 10%` original); Poison ticks: `damage * 0.60f` (`-40%`) | `LivingIncomingDamageEvent` (`LOW`) | Silent passive insulation | Fills coverage gap for mixed latex builds (`gas_mask + harness + boots`) and adds poison dampening (`NeoForgeMod.POISON_DAMAGE`, `Tags.DamageTypes.IS_POISON`, and `MAGIC` while Poisoned) without bypassing gas mask filter cleanse. |
| **Boots Shock-Absorb** | Falling with `latex_boots` worn (armor or Curios `feet`) | `fallMultiplier * 0.65f` (`-35%` fall damage) | `LivingFallEvent` (`LOW`) | `SoundEvents.GENERIC_BIG_FALL` (`0.68–0.78` pitch, vol `0.25–0.70`) + damped low `ModSounds.RUBBER_BOUNCE` thud (`0.52` pitch) on falls `>= 3.0` blocks | Composed cleanly with `WearableEvents.onLivingFall` (`0.77f * 0.65f = 0.5005f` = exact `-50%` net; `#1897`). |
| **Heels Precision Crit** | Falling critical hit while wearing `latex_heels` (armor or Curios `feet`) | `critMultiplier * 1.15f` (`+15%` piercing strike bonus) | `CriticalHitEvent` (`NORMAL`) | `ModSounds.HEEL_CLICK` (`1.38–1.50` pitch) + `CRIT` (5) | `WearableEvents.onCriticalHit` keeps stomp knockback while deferring `+15%` piercing crit & `HEEL_CLICK` here (`1.725x` clean crit multiplier, single click; `#1897`). |

---

## 6. Resolution Log — All 13 Balance Tweaks Applied & Verified (`13/13 RESOLVED`)

### For `@lc-weapons` (`WeaponMechanics.java`, `LatexWhipItem.java`, `RubberSteelMaulItem.java`, `LatexGooProjectileEntity.java`) — **ALL 5 APPLIED & VERIFIED (`#1899`, `WeaponMechanicsTest` 6/6 PASS)**
1. **`rubber_steel_blade`:** `BLADE_ATTACK_DAMAGE_MODIFIER` `8.0f -> 6.5f` (`7.5` dmg), `BLADE_ATTACK_SPEED_MODIFIER` `-2.1f -> -2.3f` (`1.7/s` -> **`12.75` DPS**, `0.996x` Netherite), `BLADE_PERFECT_PARRY_COOLDOWN_TICKS` `15 -> 25` (**APPLIED**).
2. **`rubber_steel_baton`:** `BATON_ATTACK_DAMAGE_MODIFIER` `6.0f -> 4.5f` (`5.5` dmg), `BATON_ATTACK_SPEED_MODIFIER` `-1.8f -> -1.9f` (`2.1/s` -> **`11.55` DPS**, `1.03x` Diamond) (**APPLIED**).
3. **`latex_whip`:** Preserved `WHIP_TOTAL_REACH = 5.5` & `WHIP_GOO_BONUS_RATIO = 0.50f`; trimmed `WHIP_ATTACK_DAMAGE_MODIFIER` `5.5f -> 4.0f` (`5.0` dmg) & `WHIP_ATTACK_SPEED_MODIFIER` `-2.0f -> -2.2f` (`1.8/s` -> `9.0` base / `13.5` goo / `16.88` synergy peak) + guarded block check with `!GooImmunityHelper.hasGooImmunity(target)` (**APPLIED**).
4. **`rubber_steel_maul`:** Trimmed `MAUL_ATTACK_DAMAGE_MODIFIER` `10.0f -> 9.0f` (`10.0` dmg = Netherite Axe); gated falling AoE slam in `hurtEnemy` with `MAUL_FALL_SLAM_COOLDOWN_TICKS = 60` & `MAUL_FALL_SLAM_DURABILITY_COST = 2` (**APPLIED**).
5. **`goo_sprayer` / `LatexGooProjectileEntity`:** Raised `SPRAYER_COOLDOWN_TICKS` `10 -> 18` (`0.9s`) and guarded block splash slowness with `!GooImmunityHelper.hasGooImmunity(living)` (**APPLIED**).

### For `@lc-armor-wearables` (`ModArmorMaterials.java`, `TacticalGasMaskItem.java`, `LatexGlovesItem.java`, `CuriosCompatBridge.java`, `WearableEvents.java`) — **ALL 5 APPLIED & VERIFIED (`#1897`)**
1. **`RUBBER_STEEL` KB Res:** Lowered `0.12f -> 0.08f` (`0.32` full set = `80%` of Netherite) (**APPLIED**).
2. **`TacticalGasMaskItem`:** `BONUS_VISOR_ARMOR` set `1.0 -> 0.0` (`3` helmet def matching Diamond/Netherite) (**APPLIED**).
3. **`CuriosCompatBridge`:** Removed raw Curio `Attributes.ARMOR` on overlay slots (`head`/`body`/`feet`); capped Curios harness to `+1.0` toughness & `+0.08` KB res (**APPLIED**).
4. **`LatexGlovesItem` / `WearableEvents`:** Removed redundant periodic `MobEffects.HASTE` tick so gloves grant clean `+15%` attack speed & `+20%` block break speed without double-dipping (**APPLIED**).
5. **Wave-2 Synergy Alignment (`WearableEvents`, `WearableLogic` preserved for `WearableAndArmorTest`):** `onLivingFall` set to `0.77f` (`0.77f * 0.65f ≈ 0.50f` net); `onCriticalHit` keeps stomp knockback while deferring `+15%` piercing crit & `HEEL_CLICK` to `LatexCombatSynergyHandler` (**APPLIED**).

### For `@lc-blocks-traps` (`BlockTrapMath.java`, `RubberSteelBlock.java`, `RubberSteelGrateBlock.java`, `BounceRubberBlock.java`) — **ALL 3 APPLIED & VERIFIED (`#1896`)**
1. **`rubber_steel_block` & `rubber_steel_grate`:** Blast resistance lowered `1200.0F -> 30.0F / 24.0F` (**APPLIED**).
2. **`latex_goo_trap`:** `GOO_MINING_FATIGUE_AMPLIFIER` lowered `1` (Fatigue II) `-> 0` (Fatigue I, `-70%` dig speed; Slowness IV intact) (**APPLIED**).
3. **`rubber_block`:** `BOUNCE_RESTITUTION` tuned `1.15F -> 1.05F` (**APPLIED**).
