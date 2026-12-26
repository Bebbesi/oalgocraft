# Cross-mod bridges: Mekanism <-> TFMG / Chemica

Plain-JSON recipes, loaded by KubeJS as part of the `kubejs/data` datapack. Recipe ids are
`oalgocraft:bridge/<folder>/<file>`. Minecraft only loads `*.json` from this folder, so this README is
ignored by the game. Every recipe has `neoforge:mod_loaded` conditions for each mod it names.

Validate with `python scripts/check_bridge_recipes.py`. It checks JSON, ids, mod ids and the Age rule.

## Age rule

Mekanism is Age 10, TFMG Age 8, Chemica and Power Grid Age 9 (`config/oalgocraft/ages.json`).
No bridge may hand a Mekanism (Age 10) product to a player below Age 10:

* **Into Mekanism**: the conversion runs in Mekanism's **Rotary Condensentrator** (Age 10), so only an
  Age 10 player can do it.
* **Out of Mekanism**: the conversion runs in a Create mixer (Age 8), but its input is a Mekanism fluid. A
  Mekanism fluid only comes out of Mekanism machines (no other jar in the pack makes one), so the player
  is already Age 10. The output (TFMG Age 8 or Chemica Age 9) is lower, so this never skips an Age.

All conversions are 1:1 in mB, so round trips never create fluid.

## Into Mekanism: `rotary/` (`mekanism:rotary`, fluid -> chemical only)

These recipes only work in one direction (fluid to chemical), so they never compete with Mekanism's own
chemical -> fluid recipes.

| File | Converts | Why |
|---|---|---|
| `tfmg_ethylene_to_mekanism_ethene` | fluid `tfmg:ethylene` -> chemical `mekanism:ethene` | Same compound (C2H4). TFMG tags it `c:ethylene`, Mekanism uses `c:ethene`, so Mekanism's own recipe ignores it. |
| `chemica_oxygen_to_mekanism_oxygen` | `chemica:oxygen` -> `mekanism:oxygen` | Same gas. Chemica does not tag its fluid `c:oxygen`. |
| `chemica_chlorine_to_mekanism_chlorine` | `chemica:chlorine` -> `mekanism:chlorine` | Same gas, not tagged `c:chlorine`. |
| `chemica_brine_to_mekanism_brine` | `chemica:brine` -> `mekanism:brine` | Same substance, not tagged `c:brine`. |
| `chemica_hydrofluoric_acid_to_mekanism_hydrofluoric_acid` | `chemica:hydrofluoric_acid` -> `mekanism:hydrofluoric_acid` | Same acid. Chemica tags it `c:acids/hydrofluoric`, not `c:hydrofluoric_acid`. |
| `chemica_steam_to_mekanism_steam` | `chemica:steam` -> `mekanism:steam` | Same substance, not tagged `c:steam`. |
| `chemica_liquid_hydrogen_to_mekanism_hydrogen` | `chemica:liquid_hydrogen` -> `mekanism:hydrogen` | Liquid hydrogen boils off into hydrogen gas. Chemica makes it 1:1 from `tfmg:hydrogen`. |

**Already bridged, so there is no file for them:** TFMG `hydrogen` and `sulfuric_acid`. TFMG and Mekanism
both add their fluid to the same common tags (`c:hydrogen`, `c:sulfuric_acid`), and the game merges tags.
Mekanism's own rotary recipes take `c:hydrogen` and `c:sulfuric_acid`, so the Rotary Condensentrator
already turns `tfmg:hydrogen` and `tfmg:sulfuric_acid` into Mekanism chemicals. A second recipe for the
same input would conflict with it.

## Out of Mekanism: `mixing/` (`create:mixing`, 250 mB -> 250 mB, no heat)

TFMG and Chemica recipes ask for their own fluid ids (for example `"fluid": "tfmg:hydrogen"`), so a Mekanism
fluid cannot be used in them directly. First turn the chemical back into Mekanism's fluid with the Rotary
Condensentrator (Mekanism's own recipe), then convert it in a basin:

| File | Converts |
|---|---|
| `mekanism_hydrogen_to_tfmg_hydrogen` | `mekanism:hydrogen` -> `tfmg:hydrogen` (also the hydrogen Chemica uses) |
| `mekanism_sulfuric_acid_to_tfmg_sulfuric_acid` | `mekanism:sulfuric_acid` -> `tfmg:sulfuric_acid` (used by 26 TFMG/Chemica recipes) |
| `mekanism_ethene_to_tfmg_ethylene` | `mekanism:ethene` -> `tfmg:ethylene` |
| `mekanism_oxygen_to_chemica_oxygen` | `mekanism:oxygen` -> `chemica:oxygen` |
| `mekanism_chlorine_to_chemica_chlorine` | `mekanism:chlorine` -> `chemica:chlorine` |
| `mekanism_brine_to_chemica_brine` | `mekanism:brine` -> `chemica:brine` |
| `mekanism_hydrofluoric_acid_to_chemica_hydrofluoric_acid` | `mekanism:hydrofluoric_acid` -> `chemica:hydrofluoric_acid` |
| `mekanism_steam_to_chemica_steam` | `mekanism:steam` -> `chemica:steam` |

## Items: nothing added (already unified by tags)

Checked in `_build/registry/item_tags.tsv`:

* lead: `tfmg:lead_ingot` and `mekanism:ingot_lead` are both in `c:ingots/lead`. Nuggets, raw ore,
  storage blocks, raw blocks and ores share their `c:` tags too.
* steel: `tfmg:steel_ingot` and `mekanism:ingot_steel` (plus createnuclear, createbigcannons and others)
  are in `c:ingots/steel`, and nuggets and blocks likewise.
* sulfur: `tfmg:sulfur_dust` and `mekanism:dust_sulfur` are both in `c:dusts/sulfur`. TFMG's sulfur vat
  recipe takes the tag.
* lithium: MoreMekanismProcessing already has tag-based recipes for `c:ores/lithium`,
  `c:raw_materials/lithium`, `c:ingots/lithium` -> `c:dusts/lithium` and dust -> ingot. These cover the
  TFMG lithium ore, raw lithium and ingot.

The TFMG and Chemica recipes look up these tags (for example 38 use `c:ingots/steel` and 11 use
`c:ingots/lead`), so the Mekanism copies already work in them. Only three Chemica recipes ask for a
specific TFMG item: `mixing/copper_catalyst`, `mixing/steel_based_tough_alloy` and
`vat_reaction/tetraethyllead`. They were left alone; changing them would mean replacing Chemica's own
recipes.

## Deliberately not bridged

* Every core Mekanism recipe that mekanism-tfmg-compat replaces (about 60, such as circuits, factories,
  upgrades and tier installers).
* That pack's `tfmg/recipe/crushing/sulfur.json`. It has an Age 8 Create crusher output
  `mekanism:dust_sulfur` (Age 10), which would skip an Age.
* That pack's `create:mixing` recipes that turn TFMG fluids into Mekanism fluids. They would give Mekanism
  fluids, and their buckets, to an Age 8 player. Here that direction goes through the Rotary
  Condensentrator instead.
* `chemica:hydrochloric_acid` vs `mekanism:hydrogen_chloride`: the first is the acid dissolved in water,
  the second the gas, so they are not the same substance.
* `powergrid:acid` ("Blazing Acid", made from redstone, blaze powder and water): a made-up acid, not
  sulfuric acid.

## Credit

The hydrogen, ethylene/ethene and sulfuric acid fluid pairs, and the idea of converting through a Create
mixer, come from **Mekanism The Factory Must Grow Compatibility** (`mekanism-tfmg-compat`) 0.4-1.21.1
by AkacioBahno, MIT License (https://modrinth.com/mod/mekanism-tfmg-compat). These recipes were
rewritten for this pack and are not a copy of its files. TFMG -> Mekanism now goes through the Rotary
Condensentrator, so Mekanism fluids do not reach Age 8. The fluid ingredients use the `neoforge:single`
format that Create 6.0.10+ recipes use, at 250 mB. The Chemica fluid pairs are new.
