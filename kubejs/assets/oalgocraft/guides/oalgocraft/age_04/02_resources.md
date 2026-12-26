---
navigation:
  title: 2. Tin & Bronze Alloy
  parent: index.md
  position: 20
  icon: bronze:bronze_ingot
item_ids:
  - bronze:raw_tin
  - bronze:tin_ingot
  - bronze:bronze_blend
  - bronze:bronze_ingot
  - bronze:bronze_block
---

# Tin Smelting & Bronze Alloying

Combining **copper** and **tin** produces **Bronze** — your strongest metal before wrought iron and the first pickaxe tier that can break deep-cave ores like redstone and gold.

## `a04_research` — Smelt Tin for Bronze

<Row gap="6" alignItems="center">
  <ItemImage id="bronze:tin_ingot" scale="1.5" />
  <Column>
    **Requirement:** 4x <ItemLink id="bronze:tin_ingot" /><br />
    **Rewards:** 6x <ItemLink id="minecraft:book" /> + 95 XP
  </Column>
</Row>

Mine <ItemLink id="bronze:tin_ore_block" /> or <ItemLink id="bronze:deepslate_tin_ore_block" /> underground (unlocked back in Age 3) and smelt <ItemLink id="bronze:raw_tin" /> inside your <ItemLink id="ironfurnaces:copper_furnace" />.

## `a04_signature_material` — Secure Bronze

<Row gap="6" alignItems="center">
  <ItemImage id="bronze:bronze_ingot" scale="1.5" />
  <Column>
    **Requirement:** 4x <ItemLink id="bronze:bronze_ingot" /><br />
    **Rewards:** 8x <ItemLink id="bronze:tin_ingot" /> + 90 XP
  </Column>
</Row>

You have **two crafting paths** right on a normal workbench — choose whichever saves more copper:

| Recipe | Ingredients | Output | Best Use |
| --- | --- | --- | --- |
| **Raw Blend *(cheaper!)*** | 3x <ItemLink id="minecraft:raw_copper" /> + 1x <ItemLink id="bronze:raw_tin" /> | 1x <ItemLink id="bronze:bronze_blend" /> -> smelt to **1x <ItemLink id="bronze:bronze_ingot" />** | Saves **1 copper per ingot** |
| **Direct Ingot** | 4x <ItemLink id="minecraft:copper_ingot" /> + 1x <ItemLink id="bronze:tin_ingot" /> | 1x <ItemLink id="bronze:bronze_ingot" /> | Zero extra smelting when ingots are already ready |

<Row gap="8">
  <Column><RecipeFor id="bronze:bronze_blend" /></Column>
  <Column><RecipeFor id="bronze:bronze_ingot" /></Column>
</Row>

- **How much bronze to alloy:** Between tools, sword, full armor, 2 <ItemLink id="bronze:bronze_block" /> (18 ingots), and <ItemLink id="oalgocraft:relic_bronze" /> (4 ingots), plan for **~65 bronze ingots** total.
- **Big mining upgrade:** Your <ItemLink id="oalgocraft:bronze_pickaxe" /> hits **harvest tier 2 (iron level)** — meaning you can now mine redstone, gold, emerald, and lapis veins straight underground!

**Next:** [3. Bronze Tools, Weapons & Armor](03_gear.md)
