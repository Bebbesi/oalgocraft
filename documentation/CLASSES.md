# Constellation Skill Tree (`CLASSES.md`)

OalgoCraft uses **Pufferfish's Skills** (`0.19.2`, MC 26.4) together with **Pufferfish's Attributes** (`0.8.3`),
both by Puffish. The skill tree lives under category `puffish_skills:classes`, is generated deterministically by
`scripts/gen_classes.py` into `config/puffish_skills/`, and is fully localized in English and Italian via
`kubejs/assets/oalgocraft/lang/{en_us,it_it}.json`. Open the constellation screen in game with the skills key
(default **K**, `key.puffish_skills.open`) or `/puffish_skills open`.

---

## Simultaneous Multi-Branch Design (Zero Root Lockout)

The skill tree is a unified **360° 10-Branch Celestial Astrolabe** centered on a single universal root,
**`origin_nexus`** at `(0, 0)`:

- **Zero root lockout:** `category.json` sets `"exclusive_root": false` and `connections.json` emits **0**
  `"exclusive"` edges (`198` normal bidirectional edges). No branch, notable, bridge, or keystone ever locks out
  another.
- **Immediate dual-branch opening:** Players start with **`2` skill points** (`starting_points: 2`). Unlocking
  `origin_nexus` is **free (`cost: 0`)**—granting `+2 Max Health`, `+0.5 Stamina`, and the entity tag
  `oalgocraft_origin_awakened`—and immediately illuminates all 10 branch entry stars so players can open **any two
  branches on Minute 0** and freely combine 2, 3, 5, or all 10 branches simultaneously across Ages 1–16.
- **Planar constellation geometry:** **151 nodes** (`1` Origin Nexus + `10 × 14` branch stars + `10` outer-ring
  bridges) totaling **230 tree points**, connected by **198** planar edges (`0` crossings, `151/151` directed DAG
  topological order, `151/151` BFS reachability, bounds `X ∈ [-480, +476]`, `Y ∈ [-473, +470]`, minimum normal
  node spacing `50.01 px >= 46 px`, minimum keystone spacing `71.47 px >= 60 px`).
- **Graceful mod gating:** The 13 definitions granting `irons_spellbooks:*` attributes (9 in `arcanist`, 3 in
  `scholar`, and `bridge_scholar_arcanist`) declare `"required_mods": ["irons_spellbooks"]`. All `138/138`
  non-Iron's-Spells nodes remain reachable if the mod is ever removed.
- **Scoreboard entity tags:** `origin_nexus` grants `oalgocraft_origin_awakened`, and each of the 20 apex
  keystones grants `oalgocraft_keystone_<slug>` (`21` tags total) for KubeJS scripts or selector commands
  (e.g., `@a[tag=oalgocraft_keystone_berserker]`).

---

## The 10 Constellation Branches

The astrolabe is split cleanly across two hemispheres—**East** (`x > 0`, Industry / Craft / Discovery) and
**West** (`x < 0`, Combat / Magic / Defense)—arranged in `36°` sectors so every adjacent pair forms a natural
hybrid synergy. Each branch contains **14 nodes** (`8` Minors, `4` Notables, `2` Keystones) totaling **22 points**.

| Ring # | Branch ID | Hemisphere | Constellation | Angle | Accent Hex | Playstyle & Core Stats | Twin Apex Keystones (`3 pts` each) |
|---:|---|---|---|---:|---|---|---|
| 1 | `engineer` | East (Industry) | **Machina** *(Flywheel & Pistons)* | `-72°` | `#E08E45` Copper | Block interaction reach, mining/breaking speed, stamina, blast/step utility | **Kinetic Master** *(reach, break speed, stamina)* / **Grand Automaton** *(mining & breaking speed, step height)* |
| 2 | `miner` | East (Industry) | **Fossor** *(Great Pickaxe & Veins)* | `-36°` | `#D4C36A` Slate/Gold | Ore Fortune (`+2`), pickaxe speed, mining efficiency, underwater breath & mining, fall safety | **Motherlode** *(+1 Fortune, mining speed, reach)* / **Worldbreaker** *(pickaxe speed, mining efficiency, break speed)* |
| 3 | `explorer` | East (Discovery) | **Vela** *(Winged Compass Rose)* | `0°` | `#F07C9C` Rose/Coral | Move/sprint/swim/mount speed, jump, step height, fall reduction, terrain mobility, stealth | **Windrunner** *(step height, jump, fall reduction)* / **Horizon Seeker** *(move & sprint speed, luck)* |
| 4 | `artisan` | East (Craft) | **Faber** *(Master Anvil & Prism)* | `+36°` | `#48C9B0` Teal | Anvil repair discount, luck, XP gain, axe/shovel speed, workshop reach, fast consumption | **Forgemaster** *(-8% repair cost, mining eff., reach)* / **Guildmaster** *(luck, XP gain, consuming speed)* |
| 5 | `scholar` | East (Discovery) | **Codex** *(Open Grimoire & Astrolabe)* | `+72°` | `#6ECBF5` Sky Cyan | Vanilla XP gain, anvil discount, stamina, magic/spell resist, arcane mana & tempo *(ISS)* | **Grand Enchanter** *(XP gain, repair discount, luck)* / **Omniscient Sage** *(mana, cooldown & cast speed — ISS)* |
| 6 | `arcanist` | West (Magic) | **Arcanum** *(Astral Caduceus)* | `+108°` | `#A77BF3` Violet | Max mana, mana regen, spell & magic power, school powers, cast/cooldown haste, summons *(ISS)* | **Elemental Archmage** *(mana, spell & fire/ice/lightning power — ISS)* / **Void Spellweaver** *(haste, regen, summons & blood/ender/eldritch — ISS)* |
| 7 | `ranger` | West (Combat) | **Sagitta** *(Recurve Bow & Arrow)* | `+144°` | `#F2B138` Amber | Ranged damage, bow/crossbow velocity, protection shred, stealth, sprint/agility, tamed pets | **Deadeye Sovereign** *(ranged dmg, bow velocity, prot shred)* / **Wild Beastlord** *(tamed dmg/resist, stealth)* |
| 8 | `alchemist` | West (Support) | **Phiala** *(Alembic Retort)* | `+180°` | `#4CD495` Emerald | Healing received, natural regen, fast potion/food consumption, burn & magic resist, absorption | **Elixir of Panacea** *(healing, natural regen, max HP)* / **Grand Transmutation** *(absorption, resistance, magic dmg)* |
| 9 | `sentinel` | West (Defense) | **Scutum** *(Fortified Aegis Crest)* | `-144°` | `#5DA9E9` Steel Blue | Max HP, armor, armor toughness, knockback & explosion resist, damage reflection, melee/ranged resist | **Unyielding Citadel** *(HP, armor, toughness, KB resist)* / **Thorns of Retribution** *(damage reflection, melee/ranged resist, knockback)* |
| 10 | `vanguard` | West (Combat) | **Gladius** *(Flared Greatsword)* | `-108°` | `#E85D5D` Crimson | Melee/sword/axe/mace/trident damage, attack speed, sweeping, melee reach, armor/toughness shred, life steal | **Bloodied Berserker** *(melee dmg, attack speed, life steal)* / **Armor Executioner** *(attack dmg, armor & toughness shred, melee reach)* |

---

## Outer Star-Ring: 10 Cross-Branch Bridges

At radius `R = 392 px`, **10 Cross-Branch Bridge nodes** (`cost: 1 pt`, `required_spent_points: 10`,
`required_skills: 1`, `size: 1.15`) link the Tier-2 wing notables of every adjacent branch pair. Because
`required_skills` is `1` and all connections are bidirectional, players can cross the outer ring in either
direction to weave hybrid paths without returning to the center.

| Slot | Bridge ID | Connects | Angle | Title | Exact Hybrid Bonuses |
|---|---|---|---|---|---|
| `B01` | `bridge_vanguard_engineer` | `vanguard` ↔ `engineer` | `-90°` (N) | **Battlesmith's Temper** | `+5%` Melee Damage, `+0.5` Block Reach, `+4%` Block Break Speed |
| `B02` | `bridge_engineer_miner` | `engineer` ↔ `miner` | `-54°` | **Kinetic Bore** | `+4%` Mining Speed, `+4%` Breaking Speed, `+0.5` Stamina |
| `B03` | `bridge_miner_explorer` | `miner` ↔ `explorer` | `-18°` | **Deep Spelunker** | `+5%` Fall Reduction, `+5%` Swim Speed |
| `B04` | `bridge_explorer_artisan` | `explorer` ↔ `artisan` | `+18°` | **Wayfarer's Guild** | `+2%` Movement Speed, `+2%` Sprinting Speed, `+0.5` Luck |
| `B05` | `bridge_artisan_scholar` | `artisan` ↔ `scholar` | `+54°` | **Runesmith's Atelier** | `-7%` Anvil Repair Cost, `+5%` Experience Gain |
| `B06` | `bridge_scholar_arcanist` | `scholar` ↔ `arcanist` | `+90°` (S) | **Astral Savant** *(ISS)* | `+20` Max Mana, `+5%` Spell Power, `+2%` Mana Regen |
| `B07` | `bridge_arcanist_ranger` | `arcanist` ↔ `ranger` | `+126°` | **Spellbow Conduit** | `+5%` Magic Damage, `+5%` Ranged Damage, `+5%` Bow Projectile Speed |
| `B08` | `bridge_ranger_alchemist` | `ranger` ↔ `alchemist` | `+162°` | **Wildwood Stalker** | `+5%` Stealth, `+3%` Consuming Speed, `+5%` Tamed Damage |
| `B09` | `bridge_alchemist_sentinel` | `alchemist` ↔ `sentinel` | `-162°` | **Living Aegis** | `+5%` Healing, `+3%` Natural Regen, `+2` Max Absorption, `+2%` Resistance |
| `B10` | `bridge_sentinel_vanguard` | `sentinel` ↔ `vanguard` | `-126°` | **Iron Juggernaut** | `+2` Max Health, `+1` Armor, `+2%` Life Steal, `+5%` Armor Shred |

---

## Sample Hybrid Builds (110-Point Endgame Budget)

With **`110` spendable points** (`47.8%` of the `230`-point constellation), players can fully master 3–4 branches
plus outer-ring bridges or splash across 6–8 branches:

1. **Battlesmith** *(North Arc — Frontline Industrialist)*
   - **Core Branches (`88 pts`):** `vanguard` (`22`) + `engineer` (`22`) + `miner` (`22`) + `sentinel` (`22`)
   - **Bridges & Utility (`22 pts`):** `bridge_vanguard_engineer` (*Battlesmith's Temper*), `bridge_engineer_miner`
     (*Kinetic Bore*), `bridge_sentinel_vanguard` (*Iron Juggernaut*), `bridge_miner_explorer` (*Deep Spelunker*)
     (`4 pts`), plus `18 pts` into `artisan` / `explorer` for anvil repair discounts and mobility.
   - **Signature Keystones:** *Bloodied Berserker*, *Armor Executioner*, *Kinetic Master*, *Worldbreaker*,
     *Unyielding Citadel*.
2. **Arcane Gunslinger** *(South-West Arc — Mobile Ranged Spellcaster)*
   - **Core Branches (`88 pts`):** `ranger` (`22`) + `arcanist` (`22`) + `explorer` (`22`) + `alchemist` (`22`)
   - **Bridges & Utility (`22 pts`):** `bridge_arcanist_ranger` (*Spellbow Conduit*), `bridge_ranger_alchemist`
     (*Wildwood Stalker*), `bridge_scholar_arcanist` (*Astral Savant*), `bridge_alchemist_sentinel` (*Living Aegis*),
     `bridge_miner_explorer` (*Deep Spelunker*) (`5 pts`), plus `17 pts` into `scholar` for mana/cooldown tempo and XP.
   - **Signature Keystones:** *Deadeye Sovereign*, *Void Spellweaver*, *Windrunner*, *Grand Transmutation*.
3. **Automaton Scholar** *(East Arc — Pure Tech, Crafting & Enchanting Mastery)*
   - **Core Branches (`88 pts`):** `engineer` (`22`) + `miner` (`22`) + `artisan` (`22`) + `scholar` (`22`)
   - **Bridges & Utility (`22 pts`):** `bridge_engineer_miner` (*Kinetic Bore*), `bridge_miner_explorer` (*Deep
     Spelunker*), `bridge_explorer_artisan` (*Wayfarer's Guild*), `bridge_artisan_scholar` (*Runesmith's Atelier*),
     `bridge_scholar_arcanist` (*Astral Savant*), `bridge_vanguard_engineer` (*Battlesmith's Temper*) (`6 pts`), plus
     `16 pts` into `explorer` for full-block step height, swim speed, and sprint velocity.
   - **Signature Keystones:** *Grand Automaton*, *Motherlode*, *Forgemaster*, *Grand Enchanter*.
4. **Spelunking Ranger** *(Deep-Cavern Explorer & Agile Marksman)*
   - **Core Branches (`88 pts`):** `miner` (`22`) + `explorer` (`22`) + `ranger` (`22`) + `alchemist` (`22`)
   - **Bridges & Utility (`22 pts`):** `bridge_miner_explorer` (*Deep Spelunker*), `bridge_ranger_alchemist`
     (*Wildwood Stalker*), `bridge_explorer_artisan` (*Wayfarer's Guild*), `bridge_engineer_miner` (*Kinetic Bore*)
     (`4 pts`), plus `18 pts` into `artisan` / `sentinel` for gear longevity and cavern survivability.
   - **Signature Keystones:** *Motherlode*, *Windrunner*, *Deadeye Sovereign*, *Elixir of Panacea*.
5. **Omni-Constellation** *(6–8 Branch Splash)*
   - Invest `~14 pts` per branch across 6 branches (reaching 1 keystone in each = `84 pts`), connect `8` outer-ring
     bridges (`8 pts`), and spend `18 pts` grabbing entry/notable utility in 2 additional branches (`110 pts` total).

---

## Point Economy, Cost Tiers & Progression Across Ages 1–16

### Total Point Budget (`spent_points_limit: 110`)

| Source | Points | Share | Notes |
|---|---:|---:|---|
| Starting Points (`category.json`) | **2** | 1.8% | Unlocks 2 branches immediately after free `origin_nexus` |
| Age Completion Quests (`scripts/gen_quests.py`) | **32** | 29.1% | `16 Ages × 2 pts` via `/puffish_skills points add @s puffish_skills:classes 2` |
| Skill XP Levels (`experience.json`, `level_limit: 76`) | **76** | 69.1% | `1 pt` per level across 13 anti-exploit gameplay sources (`50,071` cum XP) |
| **Total Earnable & Spendable Cap** | **110** | **100.0%** | Enforced cleanly by `spent_points_limit: 110` (`47.8%` of `230`-pt tree) |

### Cost Tiers & Global Spend Gates

Because `required_spent_points` is evaluated across the entire `puffish_skills:classes` category—not per branch—
hybrid investment unlocks higher tiers just as fast as single-branch specialization:

| Tier | `cost` | `required_spent_points` | `required_skills` | Node `size` | Node Count | Total Cost |
|---|---:|---:|---:|---:|---:|---:|
| `nexus` (`origin_nexus`, `root: true`) | `0` | `0` | `0` (root) | `1.45` | `1` | `0 pts` |
| `minor` (`t1`, slots `S01..S08`) | `1` | `0` | `1` | `1.00` | `80` (`8`/branch) | `80 pts` |
| `notable` (`t2`, slots `S09..S12`) | `2` | `6` | `1` | `1.18` | `40` (`4`/branch) | `80 pts` |
| `bridge` (outer ring `B01..B10`) | `1` | `10` | `1` | `1.15` | `10` | `10 pts` |
| `keystone` (`t3`, slots `S13..S14`) | `3` | `16` | `1` | `1.35` | `20` (`2`/branch) | `60 pts` |
| **Total Constellation** | — | — | — | — | **151 nodes** | **230 pts** |

### XP Curve & 16-Age Pacing

`experience.json` uses a bit-exact Java/Python expression (`reset_on_death: false`, `level_limit: 76`):

```text
min(45 + level * 11 + floor(level * level / 8), 1200)
```

Level `0 -> 1` costs `45 XP` (earned within the first 10–15 minutes of Age 1), scaling smoothly to a `1,200 XP/lvl`
plateau at Level `62 -> 63` (`50,071` cumulative XP to Level 76) so endgame Ages 13–16 remain brisk without
exponential grind walls.

| Age | Chapter | Target End XP Lvl | Cum XP | Cum Quest Pts | Total Pts *(Start+Q+XP)* | Progression Milestone |
|---:|---|---:|---:|---:|---:|---|
| 0 | *Spawn (Age 1 Start)* | `0` | `0` | `0` | **2** | Free `origin_nexus` + 2 branch entries immediately |
| 1 | Primitive Age | `4` | `247` | `2` | **8** | **Notables open** (`spent >= 6`) across 2+ branches |
| 2 | Stone Age | `9` | `825` | `4` | **15** | **Cross-Branch Bridges open** (`spent >= 10`) |
| 3 | Copper Age | `14` | `1,731` | `6` | **22** | **Keystones open** (`spent >= 16`); 1st Keystone or rich dual-branch |
| 4 | Bronze Age | `19` | `2,996` | `8` | **29** | Deep primary branch + secondary Notables + Bridges |
| 5 | Iron Age *(Aether / TF)* | `24` | `4,652` | `10` | **36** | 1 full branch + strong secondary + 2 Bridges |
| 6 | Medieval Age *(Nether)* | `29` | `6,730` | `12` | **43** | Nearly 2 full branches ready for Nether & Wither |
| 7 | Renaissance *(Magic)* | `34` | `9,261` | `14` | **50** | Smooth expansion into `arcanist` / `alchemist` |
| 8 | Industrial Age | `39` | `12,276` | `16` | **57** | Triple-branch synergy across combat & factories |
| 9 | Electrical Age | `44` | `15,807` | `18` | **64** | ~3 branches deeply developed |
| 10 | Atomic Age *(The End)* | `49` | `19,885` | `20` | **71** | 3 full branches (`66 pts`) + 5 Bridges for The End |
| 11 | Futuristic Age *(Moon)* | `54` | `24,541` | `22` | **78** | 3 full branches + 4th branch entering Notables/Keystones |
| 12 | Cosmic Age *(Planets)* | `59` | `29,806` | `24` | **85** | Nearly 4 full branches for outer-planet bosses |
| 13 | Divine Age *(Occult)* | `64` | `35,671` | `26` | **92** | `40%` of Constellation; XP plateau (`1,200/lvl`) reached |
| 14 | Dimensional Age *(DE)* | `68` | `40,471` | `28` | **98** | 4 full branches + extensive bridge network |
| 15 | Age of Oblivion *(Cataclysm)* | `72` | `45,271` | `30` | **104** | Peak build maturity for Cataclysm & Goety rituals |
| 16 | Age of Singularity | `76` | `50,071` | `32` | **110** | Full mastery cap (`spent_points_limit = 110`, `47.8%` of tree) |

---

## Balanced XP Sources & Anti-Exploit Rules

`experience.json` ships **13 verified Puffish `0.19.2` sources** spanning 8 gameplay loops (supplemented by the 32
Age completion quest points for tech, automation, magic, and dimension progression):

| Gameplay Loop | Puffish Source `type` | Trigger & XP Formula | Anti-Exploit Guard |
|---|---|---|---|
| **Combat & Bosses** | `puffish_skills:kill_entity` | `(max_health >= 12) * min(floor(max_health / 4 + min(dropped_xp, 40) / 5), 140)` (`tamed: include`) | `anti_farming_per_chunk: 18 kills / 300s`; `max_health >= 12` excludes passive livestock; `140 XP` boss cap |
| **Mining & Spawners** | `puffish_skills:mine_block` | `#c:ores` = `3 XP` (`4 XP` if `hardness >= 4.5`), `spawner` = `20 XP`, `amethyst_cluster` = `2 XP` | Zeroed whenever tool has `minecraft:silk_touch`; excludes `minecraft:ancient_debris`; no stone/cobble/logs |
| **Crop Farming** | `puffish_skills:mine_block` | `1 XP` per mature crop (`wheat`/`carrots`/`potatoes` `age=7`, `beetroots`/`nether_wart` `age=3`, `cocoa` `age=2`) | Strict mature block-state filter blocks plant-and-punch loops |
| **Smelting & Cooking** | `puffish_skills:smelt_item` | `count * (1` per `#c:ingots` + `8` per `netherite_scrap` + `1` per cooked food with `nutrition >= 5)` | Blocks stone, glass, charcoal, and dried kelp (`nutrition = 1`) spam |
| **Gear Forging** | `puffish_skills:craft_item` | `#c:armors` = `4 XP`; `#minecraft:{pickaxes,axes,swords}` = `2 XP` (covers OalgoCraft's Age gear) | Unstackable gear only—blocks plank/stick/ingot↔block/shovel loops |
| **Enchanting** | `puffish_skills:enchant_item` | `levels * 6` (`6 / 12 / 18 XP` for tiers 1–3) | Requires lapis + vanilla XP levels |
| **Fishing** | `puffish_skills:fish_item` | `5 XP` per catch | Natural fishing cycle |
| **Culinary Meals** | `puffish_skills:eat_food` | `(nutrition >= 6) * min(floor(nutrition / 2), 6)` (`3–6 XP` for hearty meals) | Requires `nutrition >= 6` (excludes water bottles/potions/berries; requires hunger) |
| **Husbandry, Trade & Raids** | `puffish_skills:criterion` *(5 sources)* | `bred_animals` (`4`), `tame_animal` (`10`), `villager_trade` (`3`), `cured_zombie_villager` (`25`), `hero_of_the_village` (`40`) | Verified vanilla `SimpleCriterionTrigger`s with natural cooldowns/costs |

**Explicitly banned sources** (enforced by `--validate`):
- `minecraft:brewed_potion` (Brewing Stand `PotionSlot.onTake` fires infinitely when inserting/removing the same bottle),
- `puffish_skills:increase_stat` on `*_one_cm` (per-tick `Math.round` either rounds to `0` or awards infinite sprint XP),
- `puffish_skills:take_damage` / `puffish_skills:heal` (cactus/campfire self-harm + regen loop), and
- `puffish_skills:break_block` (fires without drops, enabling place-break loops).

---

## Attribute Safety Caps & MC 26.4 Compliance

Because a pure-combat player can unlock all 5 Combat branches (`5 × 22 = 110 pts`) and a pure-industry player can
unlock all 5 Industry branches simultaneously, **every global cap below applies to the sum of all 151 nodes in the
entire constellation** (validated automatically by `scripts/gen_classes.py --validate`):

- **Canonical MC 26.4 player attributes only:** All `minecraft:*` rewards use unprefixed MC 26.4 IDs (e.g.,
  `minecraft:max_health`, `minecraft:block_interaction_range`—never legacy 1.21.1 `generic.*`/`player.*` or
  non-player attributes like `flying_speed`/`follow_range`).
- **Percentage `DynamicAttribute` operation fix:** `puffish_attributes:life_steal`, `damage_reflection`, and
  `experience` strictly use `"operation": "multiply_base"` (fixing the legacy `addition 0.05` bug that healed a
  flat `0.05 HP` instead of `5%` of damage), and `puffish_attributes:repair_cost` uses negative `"multiply_base"`.
- **Anti-godmode guards on uncapped `DynamicAttribute`s:** 41 of 42 `puffish_attributes:*` attributes are uncapped
  by AttributeFix. Hard tree-wide and composite ceilings ensure modpack + Age 16 Singularity gear never becomes
  invincible or uncontrollable:

| Category | Key Tree-Wide & Composite Safety Caps (Sum Across Entire 151-Node Tree) |
|---|---|
| **Survivability & Defense** | `max_health <= +20` *(+10 hearts)*, `armor <= +10`, `armor_toughness <= +6`, `knockback_resistance <= +0.40`, `max_absorption <= +8`, `burning_time >= -0.45`, **`resistance + <melee\|ranged\|magic>_resistance <= 0.32`** *(never immune)*, `healing <= +0.40`, `natural_regeneration <= +0.50`, `life_steal <= +0.10` (`multiply_base`), `damage_reflection <= +0.20` (`multiply_base`) |
| **Offense & Magic** | **`melee_damage + max(sword, axe, mace, trident) <= 0.50`**, `attack_damage <= +3.5`, `attack_speed <= +0.25`, `entity_interaction_range <= +0.75`, `ranged_damage <= +0.40`, **`magic_damage + irons_spellbooks:spell_power <= 0.50`**, `max_mana <= +250`, `cooldown_reduction <= +0.18`, `cast_time_reduction <= +0.20`, `armor_shred <= +0.35`, `toughness_shred <= +0.35`, `protection_shred <= +0.30` |
| **Mobility & Industry** | **`movement_speed + sprinting_speed <= 0.32`**, `jump <= +0.18`, `step_height <= +0.50`, `fall_reduction <= +0.55` *(never fall-immune)*, `stealth <= +0.45` *(never invisible)*, **`mining_speed + breaking_speed + block_break_speed + max(pickaxe, axe, shovel) <= 0.75`**, `block_interaction_range <= +2.5`, `fortune <= +2`, `repair_cost >= -0.45`, `experience <= +0.40`, `luck <= +3.0`, `stamina <= +4.0` |

---

## Regenerating, Validating & Admin Commands

### Modular Source Layout

- `scripts/classes_data/__init__.py` — shared schema dataclasses, verified 10-branch geometry (`S01..S14`),
  `origin_nexus`, all 10 `BRIDGES` (`B01..B10`), economy curve & 13 XP sources, global & composite attribute caps.
- `scripts/classes_data/combat_branches.py` — 5 West branches (`vanguard`, `sentinel`, `alchemist`, `ranger`, `arcanist`).
- `scripts/classes_data/industry_branches.py` — 5 East branches (`engineer`, `miner`, `explorer`, `artisan`, `scholar`).
- `scripts/gen_classes.py` — deterministic generator & validator for all 7 files under `config/puffish_skills/`
  (`config.json` + `categories/classes/{category,skills,definitions,connections,experience,constellation_meta}.json`).
  Never hand-edit generated JSONs under `config/puffish_skills/`.
- `scripts/gen_skill_icons.py` — reproducible generator & verifier for all **96** RGBA PNGs (`275.1 KiB`) under
  `kubejs/assets/oalgocraft/textures/gui/skills/`.

### Commands

```powershell
# Regenerate all 7 config/puffish_skills/ files deterministically
py -3 scripts/gen_classes.py

# Verify disk matches generator output AND run full DAG/spacing/lockout/economy/cap validation
py -3 scripts/gen_classes.py --check --validate

# Also verify all 96 PNG icons and EN/IT translation keys exist on disk
py -3 scripts/gen_classes.py --validate --check-assets

# Export JSON inventory of all emitted translation keys and icon paths
py -3 scripts/gen_classes.py --print-keys

# Verify all 96 celestial PNG icons & frames (valid 8-bit RGBA, transparent borders, no writes)
py -3 scripts/gen_skill_icons.py --verify --no-write
```

After regenerating, run `/reload` on the server (Pufferfish's Skills reloads trees with datapacks). Operator
management commands:

- `/puffish_skills points add <player> puffish_skills:classes <n>` — grant skill points
- `/puffish_skills skills reset <player> puffish_skills:classes` — full constellation respec
- `/puffish_skills experience add <player> puffish_skills:classes <n>` — grant skill XP

---

## EN/IT Localization & Wave 11 Animated Constellation UI

### Bilingual EN + IT Localization

Puffish Skills `0.19.2` parses every `title` and `description` via Minecraft's `ComponentSerialization.CODEC` and
syncs structured `Component` trees unresolved to clients. `gen_classes.py` emits **zero** hardcoded literal strings—
every node, bridge, nexus, and category uses `{"translate": "<key>", "fallback": "<EN text>"}`:

- **334 emitted tree/branch keys:** `oalgocraft.class.category{,.desc}` (`2`), `oalgocraft.skill.<node_id>.{title,desc}`
  (`151 × 2 = 302`), and `oalgocraft.skill.branch.<branch_id>.{title,short,tagline}` (`10 × 3 = 30`).
- **Wave 11 UI chrome keys (`oalgocraft.skills_ui.*`):** search, branch filters, zoom/center/reset controls,
  point/unlock counters, tier labels, and tooltips.
- Both `kubejs/assets/oalgocraft/lang/en_us.json` and `kubejs/assets/oalgocraft/lang/it_it.json` maintain 100% key
  and placeholder parity (`%d`/`%s`, UTF-8 no BOM). `scripts/gen_classes.py` intentionally **never** modifies
  `lang/*.json`—it only reads them during `--validate --check-assets`.

### Custom Celestial Icons & Wave 11 `OalgoSkillsScreen` Sidecar (`constellation_meta.json`)

- **96 custom RGBA PNG textures** under `kubejs/assets/oalgocraft/textures/gui/skills/`:
  - `71 × 32×32` icons: `nexus_origin.png`, `10` `branch_<id>.png` emblems, `10` `bridge_<A>_<B>.png` crests, and
    `50` shared `glyph_<name>.png` skill glyphs.
  - `25 × 48×48` tier frames: `5` tiers (`nexus`, `minor`, `notable`, `bridge`, `keystone`) × `5` variants (neutral
    tint mask `frame_<tier>.png` for Wave 11 + `locked`, `available`, `affordable`, and `unlocked` states for both
    stock Puffish and custom rendering).
- **Wave 11 sidecar (`config/puffish_skills/categories/classes/constellation_meta.json`, `schema_version: 1`):**
  Because Puffish enforces strict `noUnused` key validation on `definitions.json` (rejecting `"color"`) and discards
  `"metadata"` prior to client sync—while `ConfigReader.readCategory()` loads only its 6 known filenames—
  `constellation_meta.json` sits cleanly alongside the tree without affecting Puffish loading.
- **Vulkan / KairaVK safety:** Wave 11's animated `OalgoSkillsScreen` reads `constellation_meta.json` to draw
  parallax starfields, astrolabe rings (`r ∈ [108, 250, 392, 480]`), per-branch nebula sector wedges (`accent_hex` /
  `nebula_hex`), perimeter branch banners (`label_anchor`), pulsing tier halos, and styled constellation edges
  (`nexus_ray`, `constellation`, `bridge_ring`) exclusively through standard Minecraft 26.4 `GuiGraphics` textured
  quads and ARGB tinting—zero custom GLSL shaders, zero raw OpenGL state mutation, and zero offscreen FBOs.

---

## Licence Note

The Pufferfish's Skills licence allows its use in modpacks but not redistributing the jar. The release archives
built by `scripts/package.py` contain the jars, and so do many other mods in this pack: 111 are "All Rights
Reserved". Keep those archives private, or distribute the pack as a Modrinth/CurseForge manifest that downloads
the jars from the official site.
