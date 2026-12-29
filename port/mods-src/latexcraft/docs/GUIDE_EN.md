# LatexCraft — Complete Player & Server Administrator Guide

This guide covers all survival progression, verified registry IDs (62/62), recipes, armor & wearables, hardware-preserving dyeing & polishing, live tinted icons, 3D held weapons & combat synergies, architectural blocks & traps, 9 advancements, opt-in collar & leash privacy controls, commands, and configuration keys for **LatexCraft** on **Minecraft 26.4** (**NeoForge 26.4**, **Java 25**).

> **100% Standalone:** Every fluid, ingredient, machine, wearable, 3D held weapon/leash, block, trap, advancement, and visual effect works in pure survival with zero optional mods installed. Integrations with **Industrial Foregoing**, **Curios**, **FBX Skins**, and **JEI** enable automatically when detected.

---

## 1. Standalone Progression: Extraction & Vulcanization

The core Overworld processing loop requires no Diamonds or Netherite and progresses through three blocks: **`latex_tap` → `latex_vat` → `vulcanizer`** (organized alongside all 50 items into 7 thematic rows in the curated `LatexCraft` Creative Mode tab).

### 1.1 Tree Latex Tap (`latexcraft:latex_tap`)
- **Recipe:** 3 `minecraft:iron_ingot` + 1 `minecraft:iron_nugget` + 2 `#minecraft:planks`.
- **Placement:** Mount horizontally on the side of any wooden log (`#minecraft:logs`).
- **Behavior:**
  - Periodically extracts `latexcraft:liquid_latex` (default: **50 mB every 100 ticks / 5 seconds**, configurable).
  - If a **Latex Collection Vat (`latexcraft:latex_vat`)** sits directly underneath (or **1 air block below** for hanging tap layouts), or any NeoForge `Capabilities.Fluid.BLOCK` tank sits directly underneath, latex flows into it automatically.
  - Without a receiver below, the tap stores up to **250 mB** internally (`fill=0..3`, `dripping=true/false`, rendered with sculpted 3D bolted flange, shutoff handle, brimming cup, and hanging latex droplet models). Right-click with an empty **Glass Bottle** (`minecraft:glass_bottle`) to collect a **Raw Latex Bottle** (`latexcraft:raw_latex_bottle`).
  - Outputs a redstone comparator signal proportional to its internal cup buffer.

### 1.2 Latex Collection Vat (`latexcraft:latex_vat`)
- **Recipe:** 7 `minecraft:iron_ingot` (U-shape).
- **Capacity:** **4,000 mB** default (configurable `1,000..64,000` mB). Accepts `latexcraft:liquid_latex` as well as `industrialforegoing:latex` (`#c:latex`) when IF compat is enabled.
- **Right-Click Interactions:**
  - `minecraft:glass_bottle` → drains **250 mB** into `latexcraft:raw_latex_bottle`.
  - `latexcraft:raw_latex_bottle` → pours **250 mB** into the vat and returns `minecraft:glass_bottle`.
  - `minecraft:bucket` → drains **1,000 mB** into `latexcraft:liquid_latex_bucket`.
  - `latexcraft:liquid_latex_bucket` (or `industrialforegoing:latex_bucket`) → pours **1,000 mB** into the vat.
  - Supports external pipes/tanks via NeoForge `Capabilities.Fluid.BLOCK`, 4 rising 3D fill-level states (`latex_vat_fill1..4`), and redstone comparator output.

### 1.3 Liquid Latex (`latexcraft:liquid_latex`)
- Viscous creamy-white fluid (`latexcraft:liquid_latex` / `latexcraft:liquid_latex_flowing`) placeable via `latexcraft:liquid_latex_bucket` (`latexcraft:liquid_latex_block`) with slow viscous movement and mild buoyancy.
- **Early Furnace / Crafting Shortcuts (before building a Vulcanizer):**
  - Smelt `raw_latex_bottle` in a Furnace → `latexcraft:latex_sheet`.
  - Shapeless craft `liquid_latex_bucket` → `4× latexcraft:latex_sheet`.
  - Smelt `latex_sheet` → `latexcraft:vulcanized_rubber` (or shapeless craft `latex_sheet` + curing reagent for `2× vulcanized_rubber`).

### 1.4 Latex Vulcanizer (`latexcraft:vulcanizer`)
- **Recipe:** 4 `minecraft:iron_ingot` + 1 `minecraft:bucket` + 2 `minecraft:redstone` + 1 `minecraft:furnace` + 1 `minecraft:copper_ingot`.
- **Power:** Accepts standard **furnace fuels** OR optional **FE energy** (`20,000 FE` buffer, default **20 FE/tick** via `Capabilities.Energy.BLOCK`).
- **Internal Fluid Tank:** **4,000 mB** (fill via fluid pipes, direct right-click with `raw_latex_bottle` / `liquid_latex_bucket` / `industrialforegoing:latex_bucket`, or by placing containers into the primary input slot).
- **Textured HQ GUI & Ambient Curing Steam:**
  - Blits `assets/latexcraft/textures/gui/vulcanizer.png` (`256×256`) with a beveled dark-slate chassis (`176×166`), animated creamy liquid-latex tank gauge with rising ripple & shifting glossy meniscus, glowing cyan FE energy bar, flickering furnace flame, glossy pink-magenta progress arrow with traveling sheen, and hover tooltips showing exact `mB / 4000 mB`, `FE / 20000 FE`, curing `%` + remaining seconds, and fuel burn time / FE-powered status.
  - While actively curing (`LIT=true`), emits rising curing steam wisps (`SMOKE` and `CAMPFIRE_COSY_SMOKE` from the top pressure hatch or upper front vent), occasional warm coil embers (`SMALL_FLAME`), and soft autoclave crackle + steam sizzle sounds.
- **Vulcanizer Recipes (`latexcraft:vulcanizing`):**

| Primary Input | Catalyst | Fluid (`#c:latex`) | Output | Time | XP |
|---|---|---:|---|---:|---:|
| `latexcraft:raw_latex_bottle` | — | — | `2× latexcraft:latex_sheet` | 120t (6s) | 0.35 |
| — | — | 250 mB | `2× latexcraft:latex_sheet` | 140t (7s) | 0.35 |
| `latexcraft:latex_sheet` | `minecraft:coal` or `minecraft:charcoal` | — | `2× latexcraft:vulcanized_rubber` | 160t (8s) | 0.50 |
| — | `minecraft:coal` | 500 mB | `3× latexcraft:vulcanized_rubber` | 180t (9s) | 0.55 |
| — | `minecraft:slime_ball` | 250 mB | `6× latexcraft:latex_goo_ball` | 100t (5s) | 0.30 |
| `latexcraft:vulcanized_rubber` | `minecraft:iron_ingot` | — | `1× latexcraft:rubber_steel_ingot` | 220t (11s) | 0.65 |
| `latexcraft:vulcanized_rubber` | `minecraft:iron_ingot` | 250 mB | `2× latexcraft:rubber_steel_ingot` | 240t (12s) | 0.75 |

### 1.5 Core Ingredients (9 IDs)
- `latexcraft:raw_latex_bottle` — Raw Latex Bottle (250 mB).
- `latexcraft:latex_sheet` — Glossy Latex Sheet (base material for wearables and glossy blocks).
- `latexcraft:vulcanized_rubber` — Vulcanized Rubber (cured rubber for bounce blocks, soles, and rubber-steel).
- `latexcraft:rubber_steel_ingot` / `latexcraft:rubber_steel_nugget` — Rubber-Steel Ingot & Nugget (alloy positioned between Diamond and Netherite).
- `latexcraft:latex_goo_ball` — Latex Goo Ball (ammo for `goo_sprayer` and goo trap ingredient).
- `latexcraft:filter_cartridge` — Respirator Filter Cartridge (recharges `gas_mask` and `tactical_gas_mask`).
- `latexcraft:steel_ring` — Polished Steel D-Ring (hardware for harness, collars, leash, and tether post).
- `latexcraft:latex_strap` — Glossy Latex Strap (hardware for harness, whip, collars, and boots).

---

## 2. Optional Industrial Foregoing Integration

When `industrialforegoing` is loaded and `enableIfCompat = true` in `config/latexcraft-local.toml`:
- **Shared `#c:latex` Fluid Tag:** `industrialforegoing:latex` feeds `latex_vat` and `vulcanizer` seamlessly via pipes or `industrialforegoing:latex_bucket`.
- **7 Conditional Recipes (`neoforge:mod_loaded` `"industrialforegoing"`):**
  - *Crafting:*
    - `industrialforegoing:latex_bucket` → `latexcraft:liquid_latex_bucket`
    - `industrialforegoing:latex_bucket` + `4× minecraft:glass_bottle` → `4× latexcraft:raw_latex_bottle`
    - `industrialforegoing:dryrubber` → `1× latexcraft:vulcanized_rubber`
    - `industrialforegoing:dryrubber` + `minecraft:slime_ball` → `2× latexcraft:latex_goo_ball`
    - `industrialforegoing:plastic` → `2× latexcraft:latex_sheet`
  - *Vulcanizer (`latexcraft:vulcanizing`):*
    - `industrialforegoing:dryrubber` → `2× latexcraft:vulcanized_rubber` (140 ticks, 0.45 XP)
    - `industrialforegoing:plastic` → `3× latexcraft:latex_sheet` (120 ticks, 0.40 XP)
- **Common Tags:** `c:latex`, `c:rubber`, `c:plastics`, `c:ingots/rubber_steel`, `c:nuggets/rubber_steel`, `c:storage_blocks/rubber_steel`.

---

## 3. Armor, Wearables, 13/13 3D FBX Models & Curios Slots

LatexCraft defines two armor tiers:
- **`LATEX`:** Durability multiplier `18`, total defense `13` (2/5/4/2), toughness `0.5`/piece, enchantability `22`, repaired via `#latexcraft:repairs_latex_armor` (`latex_sheet`, `vulcanized_rubber`).
- **`RUBBER_STEEL`:** Durability multiplier `35` (between Diamond `33` and Netherite `37`), total defense `20` (3/8/6/3), toughness `2.5`/piece (`10.0` total), knockback resistance `0.08`/piece (`0.32` total), enchantability `16`, repaired via `#latexcraft:repairs_rubber_steel_armor` (`rubber_steel_ingot`).

### 3.1 Wearables & Slot Matrix (Vanilla + Curios + 13/13 3D FBX)

With **Curios API** installed (`enableCuriosCompat = true`), `data/latexcraft/curios/entities/player.json` registers the 5 player slots `head`, `necklace`, `body`, `hands`, and `feet`. Items worn in Curios overlay slots preserve all special utilities and 3D FBX rendering without stacking raw armor defense on top of vanilla armor. With **FBX Skins** (`fbxskins`) installed, **100% of all 14 wearable items** render via **13 bespoke Callie-rigged `.fbx` models** (and `LatexArmorLayer` renders crisp distinct vanilla fallbacks for all 13 slots when `fbxskins` is absent).

| Item ID | Name | Vanilla Slot | Curios Slot | 3D FBX Slot | Perks & Active Mechanics |
|---|---|---|---|---|---|
| `latexcraft:gas_mask` | Latex Gas Mask | Head (`HEAD`) | `head` | `GAS_MASK` | Blocks and cleanses **Poison, Wither, Nausea, Blindness, Darkness** (`-20` charge per cleanse) and provides underwater **Water Breathing** (`-1`/tick). Base filter charge: **6,000 ticks** (5 min). Periodic respirator audio (`gas_mask_breath`). |
| `latexcraft:tactical_gas_mask` | Tactical Latex Gas Mask | Head (`HEAD`) | `head` | `TACTICAL_GAS_MASK` | All `gas_mask` immunities with Rubber-Steel armor stats (`3` def, `2.5` tough, `0.08` KB res), **2× filter capacity** (**12,000 ticks**), and **Night Vision** toggled via **Sneak + Right-Click** (`-1` charge per 4 ticks). Enabling NV lights up **full-bright glowing electric-cyan NV optics** on both 3D FBX (`TactMask_Emissive`) and vanilla `LatexArmorLayer`! |
| `latexcraft:latex_catsuit_chest` | Glossy Latex Catsuit Bodice | Chest (`CHEST`) | `body` | `CATSUIT` | `-35%` lightning damage per piece (`-70%` pair). Wearing both chest + leggings grants **+10% movement speed** and **+0.04 jump strength**, plus a subtle sprint squeak cue (`latex_squeak`). |
| `latexcraft:latex_catsuit_leggings` | Glossy Latex Catsuit Leggings | Legs (`LEGS`) | — | `CATSUIT` | Pairs with the Catsuit Bodice for agility and lightning insulation (supports independent upper/lower dye colors and gloss tiers on `latex_catsuit.fbx`). |
| `latexcraft:latex_harness` | Glossy Latex Harness | Chest (`CHEST`) | `body` | `HARNESS` | In Chest: `4` def, `2.0` tough, `0.15` KB res (in Curios `body`: `+1.0` tough, `+0.08` KB res). **Collar Synergy:** worn alongside any collar adds `+1.0` toughness and `+0.15` knockback resistance. |
| `latexcraft:latex_gloves` | Opera Latex Gloves | Offhand (`OFFHAND`) | `hands` | `GLOVES` | **+15% Attack Speed** and **+20% Block Break Speed** (shared modifier IDs prevent double-stacking between offhand and Curios). |
| `latexcraft:latex_boots` | Knee-High Latex Boots | Feet (`FEET`) | `feet` | `BOOTS` | **Full goo trap immunity**, **~-50% total fall damage** (composed with *Boots Shock-Absorb* + muffled landing thump on falls `>= 3` blocks), **+0.45 water movement efficiency**, and controlled water-slide sprint propulsion. |
| `latexcraft:latex_heels` | Stiletto Latex Heels | Feet (`FEET`) | `feet` | `HEELS` | **Full goo trap immunity**, `-15%` fall damage, **+0.08 jump strength**, critical-hit stomp knockback, **+15% falling piercing crit bonus** (*Heels Precision Crit*), rhythmic `heel_click` audio, and subtle sprint/landing **metallic heel sparks** on stone/metal surfaces (`LatexClientFxEvents`). |
| `latexcraft:latex_collar` | Latex D-Ring Collar | Head (`HEAD`) / `OFFHAND` | `necklace` | `COLLAR` | Durability `256`, **6.0-block** elastic leash slack, activates Harness synergy, calibrated live 3D front D-ring anchor. |
| `latexcraft:reinforced_collar` | Reinforced Rubber-Steel Collar | Head (`HEAD`) / `OFFHAND` | `necklace` | `REINFORCED_COLLAR` | Durability `1,024` (anti-break on snap), **8.0-block** elastic leash slack, activates Harness synergy, dedicated armored posture collar mesh with calibrated front shackle D-ring anchor. |
| `latexcraft:rubber_steel_helmet`, `latexcraft:rubber_steel_chestplate`, `latexcraft:rubber_steel_leggings`, `latexcraft:rubber_steel_boots` | Rubber-Steel Armor Set | `HEAD` / `CHEST` / `LEGS` / `FEET` | — | `RUBBER_STEEL_*` (4 slots) | `3/8/6/3` defense, `-20%` electricity damage per piece, **melee knockback rebound** on attackers with `2+` pieces (15t cooldown). `rubber_steel_boots` grants **full goo trap immunity**. Dedicated 4-piece sculpted exosuit 3D FBX models (with contoured fox-ear cutouts on the helmet, rigid brushed-steel armor plates, and commando soles). |

### 3.2 Recharging Gas Mask Filters
Recharge `gas_mask` or `tactical_gas_mask` using `latexcraft:filter_cartridge` in **three ways**:
1. **Crafting Grid:** Mask + `filter_cartridge` (`latexcraft:gas_mask_recharge`).
2. **Inventory Quick-Reload:** Pick up a `filter_cartridge` on the cursor and **right-click** directly onto the mask.
3. **Anvil:** Mask + `filter_cartridge` (`1` XP level).

---

## 4. Hardware-Preserving Selective Dyeing, Live Tinted Icons, 4-Tier Polishing & Washing

All **11 dyeable latex items** (`gas_mask`, `tactical_gas_mask`, `latex_catsuit_chest`, `latex_catsuit_leggings`, `latex_harness`, `latex_gloves`, `latex_boots`, `latex_heels`, `latex_collar`, `reinforced_collar`, `latex_leash`) support custom dyeing, 4-tier gloss polishing, and water cauldron washing:

### 4.1 Hardware-Preserving Selective Dyeing (`latexcraft:special_latex_dye`)
- Craft any dyeable item with **one or more of the 16 Minecraft dyes** (or `#c:dyes/*`).
- Multiple dyes blend using Minecraft's intensity-preserving color mixer and write both `latexcraft:latex_color` (ARGB) and `minecraft:dyed_color` (RGB), keeping 3D FBX wearables, live inventory icons, vanilla overlays, collars, and elastic leashes synchronized.
- **Selective Hardware Preservation:** Dyeing tints **ONLY** the latex/rubber body surfaces — chrome buckles, steel armor plates, zippers, D-rings, dark smoked visors, glowing cyan NV optics, vulcanized boot soles, and crimson stiletto outsoles ALWAYS remain untinted (`0xFFFFFFFF`) across both 3D FBX models (`FbxMaterialPolisher`) and inventory icons!
- **Live Inventory Dye-Tinted Wearable Icons (`LatexItemTints`):** All **10** dyeable wearables (`gas_mask`, `tactical_gas_mask`, `latex_catsuit_chest`, `latex_catsuit_leggings`, `latex_harness`, `latex_gloves`, `latex_boots`, `latex_heels`, `latex_collar`, `reinforced_collar`) use the custom MC 26.4 `ItemTintSource` **`latexcraft:latex_color`** (`models/item/<name>_tinted.json`), tinting `layer0` (`textures/item/<name>_tint_base.png`) live in inventory, hotbar, GUI, and ground drops while keeping `layer1` (`textures/item/<name>_hardware_overlay.png`) crisp and untinted. (`latex_leash` uses a sculpted 3D held model and applies its dye color to the rendered leash cord.)
- Preserves gloss tier, filter charge, durability, and enchantments.

### 4.2 4-Tier Gloss Polishing (`latexcraft:special_latex_polish`)
- Craft any dyeable item with **1–3 polishing agents**: `minecraft:honeycomb` or `latexcraft:raw_latex_bottle` (returns empty `minecraft:glass_bottle`).
- Each agent advances `latexcraft:latex_gloss` by one tier through the 4 finishes:

| Tier | Label | Gloss Value | Visual Finish |
|---|---|---:|---|
| 0 | **Matte** | `0.25` (`25%`) | Soft satin vulcanized rubber |
| 1 | **Glossy** | `0.60` (`60%`) | Smooth satin-gloss latex |
| 2 | **High-Gloss** | `0.85` (`85%`) *(fresh craft default: `0.92`)* | Crisp studio-gloss latex |
| 3 | **Mirror Wet** | `1.00` (`100%`) | Maximum wet-look specular highlight + subtle ambient **Mirror-Wet glossy glint sparkles** while moving (`LATEX_GLOSS >= 0.98`, unlocks advancement `latexcraft:mirror_finish`) |

> Freshly crafted items (`0.92`, starting in *High-Gloss*) advance to **Mirror Wet (`1.00`)** with 1 agent, **Matte (`0.25`)** with 2 agents, and **Glossy (`0.60`)** with 3 agents.

### 4.3 Water Cauldron Washing
- **Right-click** any dyed or custom-gloss item on a **Water Cauldron** (`minecraft:water_cauldron`, level `>= 1`).
- Resets color and gloss back to default **Jet Black (`#14161A`)** and **`92%`** gloss, clears `minecraft:dyed_color`, lowers cauldron water level by 1, and preserves durability, enchantments, and filter charge.

### 4.4 Enriched Tooltips
Wearable tooltips automatically display the color name + `#RRGGBB` hex, 4-tier finish label, `[Curios: <Slot>]` badge, `[3D FBX Avatar]` badge, and live **Rubber Insulation (`X/3+`)** set progress (plus advanced `F3+H` dye/polish/wash instructions).

---

## 5. Weapons, Sculpted 3D Held Models & Combat Synergies

### 5.1 Weapons (`RubberSteelMaterial`: `1850` durability, `18` enchantability, repaired with `rubber_steel_ingot`)

All 5 weapons plus `latexcraft:latex_leash` use MC 26.4 `minecraft:display_context` item definitions (`assets/latexcraft/items/<name>.json`): displaying sharp 2D pixel icons (`latexcraft:item/<name>`) in `gui`, `fixed`, `head`, and `on_shelf` views, and **bespoke sculpted multi-element 3D models** (`assets/latexcraft/models/item/<name>_3d.json`, textured from `textures/item/weapon_3d_atlas.png`) in 1st-person hands, 3rd-person hands, and ground drops (complete with emissive cyan shock accents and a translucent frosted-glass goo canister on `goo_sprayer_3d`).

| Weapon (Item ID) | Base Dmg | Speed | Raw DPS | Active Ability & Cooldown |
|---|---:|---:|---:|---|
| **Rubber-Steel Shock Baton** (`latexcraft:rubber_steel_baton`) | `5.5` | `2.1/s` | `11.55` | `+0.6` knockback. **Right-click:** `4.5`-block shockwave (`4.0` dmg, radial push, Slowness II + Weakness I for `60` ticks, `baton_shock`, `100t` / `5s` CD). |
| **Rubber-Steel Bounce Maul** (`latexcraft:rubber_steel_maul`) | `10.0` | `0.9/s` | `9.00` | `+1.5` knockback, `5s` shield disable. **Falling smash** (`>= 1.5` blocks, `60t` / `3s` CD) or **Right-click** (`140t` / `7s` CD): `5.0`-block AoE elastic ground slam (`6–16` dmg + upward launch, `rubber_bounce`, **zero self-damage**). |
| **Glossy Latex Whip** (`latexcraft:latex_whip`) | `5.0` | `1.8/s` | `9.00` | `1400` durability, **5.5-block reach** (`+2.5`). **Right-click:** `6.5`-block crack (`whip_crack`, `4.0` dmg, `22t`/`14t` CD) pulling light/medium targets inward. **+50% bonus damage** against entities stuck in goo! |
| **Rubber-Steel Katana** (`latexcraft:rubber_steel_blade`) | `7.5` | `1.7/s` | `12.75` | `+0.35` sweep ratio. **Hold Right-click:** elastic parry (up to `40t`) mitigating **60%** incoming damage (`35t` CD) or **80% on Perfect Parry** within the first `10t` (`25t` CD, `+3.0` counter recoil + heavy rebound knockback, `rubber_bounce`). |
| **Pressurized Goo Sprayer** (`latexcraft:goo_sprayer`) | `2.5` (direct) | — (`18t` CD) | — | `640` durability. Fires `latexcraft:latex_goo_projectile` using `latexcraft:latex_goo_ball` (free in Creative): applies Slowness III + Oozing (`120t`) on hit and coats surfaces with temporary `latex_goo_trap` puddles (`goo_squelch`). |

### 5.2 Combat Synergies (`com.latexcraft.combat`)
1. **Whip + Goo Synergy:** Hitting a Goo-slowed target (inside `latex_goo_trap` / `solid_goo_block` without immune footwear, tagged with `Slowness + Oozing`, or `Slowness II+` + `Mining Fatigue`) with `latex_whip` triggers an extra **+25% snap crit bonus** on top of the whip's +50% goo bonus, with crisp `whip_crack` audio and slime/crit particles.
2. **Rubber Insulation Set Bonus:** Wearing **`>= 3` distinct insulating wearable categories** among the 14 latex & rubber-steel wearables (head, chest, harness, legs, feet, hands, collar — across armor, Curios, and offhand) grants **-40% lightning/shock damage** (global safety floor `>= 10%` original) and **-40% poison tick damage**.
3. **Boots Shock-Absorb:** Wearing `latex_boots` applies a `-35%` fall-damage multiplier (composed with `WearableEvents` for **~-50% net fall damage**) plus a heavy rubber landing thump on falls `>= 3` blocks.
4. **Heels Precision Crit:** Falling critical hits while wearing `latex_heels` gain a **+15% piercing strike multiplier** (`1.15×`), crit sparks, stomp knockback, and `heel_click`.

---

## 6. Decorative Blocks, Functional Blocks & Traps

All 12 custom non-cube functional/machine blocks (`latex_tap`, `latex_tap_filled`, `latex_tap_dripping`, `latex_vat`, `latex_vat_fill1..4`, `tether_post`, `pressure_goo_mine`, `pressure_goo_mine_triggered`, `latex_goo_trap`) feature sculptural multi-element 3D architectural JSON models mapped cleanly onto LatexCraft's HQ block textures.

### 6.1 Glossy Decorative Suite (9 IDs)
Rubberized step feel with subtle `latex_squeak` accents:
- `latexcraft:black_latex_block`, `crimson_latex_block`, `pink_latex_block`, `cyan_latex_block`, `white_latex_block`, `smoked_latex_block`
- `latexcraft:latex_panel`, `latexcraft:latex_tiles`, `latexcraft:hazard_rubber_block`

### 6.2 Functional, Reinforced & Trap Blocks (8 IDs)
- **`latexcraft:padded_latex_block`:** Absorbs **-80% fall damage** (`0.20×`) and softly dampens movement/jump (`0.85×`).
- **`latexcraft:rubber_block`:** **Zero fall damage** and super-elastic upward rebound (`restitution = 1.05`, `rubber_bounce`). **Sneak** on landing to cancel bounce.
- **`latexcraft:rubber_steel_block`:** Blast-resistant reinforced block (`blastResistance = 30.0`, `hardness = 6.0`, `-25%` fall damage).
- **`latexcraft:rubber_steel_grate`:** Waterloggable (`waterlogged`), cutout industrial grate (`blastResistance = 24.0`, `hardness = 5.0`).
- **`latexcraft:latex_goo_trap`:** Thin 3-tier organic glossy snare puddle applying **Slowness IV** + **Mining Fatigue I** (`40t`) and heavy velocity damping (`0.25×` horizontal, `0.55×` vertical). **100% bypassed** by `latex_boots`, `latex_heels`, or `rubber_steel_boots`. Sprayed/mine puddles set `temporary=true` and decay after `400` ticks (20s, configurable). **Anti-Dupe Loot Table (`data/latexcraft/loot_table/blocks/latex_goo_trap.json`):** only permanent player-placed traps (`temporary=false`) drop `latexcraft:latex_goo_trap`; temporary puddles (`temporary=true`) drop nothing when broken.
- **`latexcraft:pressure_goo_mine`:** Triggers on non-sneaking living entities, detonating into a **3×3** splat of temporary `latex_goo_trap` plus a small elastic upward pop (`goo_squelch`).
- **`latexcraft:solid_goo_block`:** Viscous quicksand-like rubber cube (`-90%` fall damage, no suffocation). Goo-immune footwear walks cleanly across the top; others can jump repeatedly to escape.
- **`latexcraft:tether_post`:** Waterloggable steel/latex post with hollow 3D chrome top D-ring anchor (`y = 0.90625`) for `latex_leash`.

---

## 7. Survival Advancements (9 Milestones)

All 9 advancements under `data/latexcraft/advancement/` form a standalone-reachable acyclic progression tree rooted at `latexcraft:root`:

| Advancement ID | Title | Parent | Frame | Icon | Unlock Condition |
|---|---|---|---|---|---|
| `latexcraft:root` | **LatexCraft** | *(root)* | `task` | `latex_tap` | Craft `latex_tap` or obtain `raw_latex_bottle` |
| `latexcraft:tapping` | **Sap & Shine** | `root` | `task` | `raw_latex_bottle` | Obtain `raw_latex_bottle` or `liquid_latex_bucket` |
| `latexcraft:vulcanizing` | **Heat & Cure** | `tapping` | `task` | `vulcanizer` | Obtain `vulcanized_rubber` |
| `latexcraft:rubber_steel` | **Composite Alloy** | `vulcanizing` | `goal` | `rubber_steel_ingot` | Forge `rubber_steel_ingot` |
| `latexcraft:full_latex_set` | **Head-to-Toe Gloss** | `vulcanizing` | `challenge` | `gas_mask` | Collect `gas_mask` or `tactical_gas_mask`, `latex_catsuit_chest`, `latex_catsuit_leggings`, and `latex_boots` or `latex_heels` |
| `latexcraft:tactical_ops` | **Tactical Ops** | `vulcanizing` | `goal` | `tactical_gas_mask` | Craft `tactical_gas_mask` |
| `latexcraft:armored_rubber_steel` | **Composite Juggernaut** | `rubber_steel` | `challenge` | `rubber_steel_chestplate` | Forge all 4 `rubber_steel_{helmet,chestplate,leggings,boots}` pieces |
| `latexcraft:mirror_finish` | **Mirror Finish** | `vulcanizing` | `goal` | `latex_heels` | Polish any of the 11 dyeable latex items to **Mirror Wet** (`latexcraft:latex_gloss = 1.0`) |
| `latexcraft:collar_and_leash` | **On a Short Leash** | `vulcanizing` | `task` | `latex_leash` | Obtain `latex_collar` or `reinforced_collar` together with `latex_leash` |

---

## 8. Opt-In Collar & Elastic Leash System (Privacy & Safety)

The collar and leash system is multiplayer-safe with **server-enforced opt-in consent** and **instant self-release**.

### 8.1 Usage & Safety Rules
1. **Mobs:** Right-click any living mob (except Armor Stands) with `latexcraft:latex_leash` to attach or detach (`leash_attach`).
2. **Players (Strict Opt-In):**
   - The target player must wear `latexcraft:latex_collar` (`6.0`-block slack) or `latexcraft:reinforced_collar` (`8.0`-block slack) in Curios `necklace`, vanilla `HEAD`, or `OFFHAND`.
   - The target player must explicitly opt in via `/latexcraft leash allow` or `/latexcraft leash trust <player>`. Consent defaults to **OFF** for all players.
3. **Tethering:** While holding leashed target(s), right-click a **`latexcraft:tether_post`** or any `#minecraft:fences` block to anchor them; right-click again to detach.
4. **Holder Quick-Release:** **Sneak + Right-Click** in air with `latex_leash` releases all targets you are holding.
5. **Guaranteed Instant Escape:** Any leashed player can break free **immediately at any time** by pressing **`Shift+K`** (rebindable via `key.latexcraft.leash_release`) or running **`/latexcraft leash release`**.
6. **Automatic Safety Cleanup:** Powered by damped Hooke's-law elastic spring physics; automatically snaps/cleans up beyond **`24` blocks** (configurable), on dimension transfer, on death, or on logout.

### 8.2 Leash Privacy Commands (No OP Required)

| Command | Effect |
|---|---|
| `/latexcraft leash allow` | Enables opt-in leashing from any player while wearing a collar. |
| `/latexcraft leash deny` | Disables opt-in, clears trusted players, and immediately detaches any active leash. |
| `/latexcraft leash trust <player>` | Allows a specific player to leash you when wearing a collar. |
| `/latexcraft leash untrust <player>` | Removes a player from your trusted list (immediately detaching if held by them). |
| `/latexcraft leash release` | Immediately frees yourself if leashed, or releases all targets you hold. |
| `/latexcraft leash status` | Displays opt-in status, trusted list, active collar range, and current leash link. |

---

## 9. Client `/latexcraft fbx` 13-Slot Live Tuning Commands

With **FBX Skins** (`fbxskins`) installed, tune any of the **13 sculpted 3D wearables** live on any custom avatar (persisted immediately to `config/latexcraft-fbx-client.toml`):

| Client Command | Description |
|---|---|
| `/latexcraft fbx` or `/latexcraft fbx info` | Displays master toggles, Iris/shader status, baked `N/13` asset stats, and all 13 piece offsets/scales. |
| `/latexcraft fbx reload` | Reloads `latexcraft-fbx-client.toml` and invalidates/rebakes all 3D FBX wearable caches. |
| `/latexcraft fbx offset <piece> <x> <y> <z>` | Sets fine XYZ translation offset in meters (`-0.5` .. `+0.5`) for a piece or group (`boots_heels`, `rubber_steel`). |
| `/latexcraft fbx scale <piece> <s>` | Sets uniform scale multiplier (`0.75` .. `1.25`) for a piece or group (`boots_heels`, `rubber_steel`). |
| `/latexcraft fbx toggle <target>` | Toggles visibility for any piece, `boots_heels`, `rubber_steel`, `all` (master FBX toggle), `first_person_head` (hides all 3 head wearables in local 1st-person view), or `iris_shadow`. |
| `/latexcraft fbx gloss <boost>` | Sets specular gloss boost multiplier (`0.0` .. `2.0`, default `1.0`). |
| `/latexcraft fbx reset [piece]` | Resets one piece/group (or all FBX settings if omitted) back to defaults. |

- **Valid 13 `<piece>` names:** `gas_mask`, `tactical_gas_mask`, `catsuit`, `harness`, `gloves`, `boots`, `heels`, `collar`, `reinforced_collar`, `rubber_steel_helmet`, `rubber_steel_chestplate`, `rubber_steel_leggings`, `rubber_steel_boots` — plus group shortcuts **`boots_heels`** (`footwear`) and **`rubber_steel`** (`rs`).

---

## 10. Configuration Reference (Server & Client)

### `config/latexcraft-local.toml` (`ModConfig.COMMON_SPEC`)

| Section | Key | Default | Range | Description |
|---|---|---:|---|---|
| `[fluids]` | `tapDripIntervalTicks` | `100` | `10..2400` | Ticks between drips from a `latex_tap`. |
| `[fluids]` | `tapDripAmountMb` | `50` | `1..1000` | Millibuckets of liquid latex produced per drip. |
| `[fluids]` | `vatCapacityMb` | `4000` | `1000..64000` | Maximum `latex_vat` tank capacity (mB). |
| `[vulcanizer]` | `vulcanizerBaseTicks` | `200` | `20..2400` | Base curing duration (ticks) for fallback recipes. |
| `[vulcanizer]` | `vulcanizerFePerTick` | `20` | `0..1000` | Optional FE/tick power draw for the Vulcanizer. |
| `[wearables]` | `gasMaskFilterDurationTicks` | `6000` | `200..72000` | Active protection ticks per full filter charge. |
| `[leash]` | `leashDefaultLength` | `6.0` | `2.0..16.0` | Elastic slack length (blocks) for `latex_collar`. |
| `[leash]` | `leashReinforcedLength` | `8.0` | `2.0..20.0` | Elastic slack length (blocks) for `reinforced_collar`. |
| `[leash]` | `leashSnapDistance` | `24.0` | `8.0..64.0` | Hard safety snap distance (blocks). |
| `[traps]` | `gooTemporaryDecayTicks` | `400` | `40..6000` | Lifetime (ticks) of sprayed/mine temporary goo puddles. |
| `[compat]` | `enableIfCompat` | `true` | `true/false` | Enables Industrial Foregoing fluid & recipe interop. |
| `[compat]` | `enableCuriosCompat` | `true` | `true/false` | Enables Curios equipment slot interop. |

### `config/latexcraft-client.toml` (`ModConfig.CLIENT_SPEC`)

| Section | Key | Default | Range | Description |
|---|---|---:|---|---|
| `[rendering]` | `enableFbxWearables` | `true` | `true/false` | Enables 3D FBX wearables on `fbxskins` avatars. |
| `[rendering]` | `enableGasMaskHudOverlay` | `true` | `true/false` | Shows subtle first-person gas mask visor overlay. |
| `[rendering]` | `enableLatexAmbientSounds` | `true` | `true/false` | Enables subtle ambient heel clicks, stiletto heel sparks, squeaks, and respirator breath cues. |
| `[rendering]` | `fbxBoneCacheTimeoutMs` | `500` | `100..5000` | Stale expiry timeout (ms) for cached 3D collar/hand anchors. |

### `config/latexcraft-fbx-client.toml` (`LatexClientConfig.SPEC`)
Stores `[general]` (`enableFbxWearables`, `glossSpecularBoost`, `firstPersonHideHeadWearables`, `irisSafeShadowPass`), `[visibility]` (all 14 toggles: `showGasMask`, `showTacticalGasMask`, `showCatsuit`, `showHarness`, `showGloves`, `showBootsHeels`, `showBoots`, `showHeels`, `showCollar`, `showReinforcedCollar`, `showRubberSteelHelmet`, `showRubberSteelChestplate`, `showRubberSteelLeggings`, `showRubberSteelBoots`), and `[pieces.<piece>]` (`offsetX`, `offsetY`, `offsetZ`, `scale`) for all 13 pieces. See [FBXCRAFT_INTEGRATION.md](FBXCRAFT_INTEGRATION.md) for the full 3D rendering, selective dyeing, emissive NV, and retargeting reference.
