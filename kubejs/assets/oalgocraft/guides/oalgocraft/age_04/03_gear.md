---
navigation:
  title: 3. Bronze Gear
  parent: index.md
  position: 30
  icon: oalgocraft:bronze_pickaxe
item_ids:
  - oalgocraft:bronze_pickaxe
  - oalgocraft:bronze_axe
  - oalgocraft:bronze_shovel
  - oalgocraft:bronze_hoe
  - oalgocraft:bronze_sword
  - oalgocraft:bronze_spear
  - oalgocraft:bronze_helmet
  - oalgocraft:bronze_chestplate
  - oalgocraft:bronze_leggings
  - oalgocraft:bronze_boots
---

# Bronze Tools, Weapons & Armor

OalgoCraft **Bronze** gear uses **`#c:ingots/bronze`** (<ItemLink id="bronze:bronze_ingot" />) paired with **<ItemLink id="minecraft:stick" />** handles — matching vanilla iron mining power and offering sturdy protection against savanna bosses.

## Mandatory Tools

All four tools branch directly off **`a04_signature_material`**:

| Quest | Item | Cost | Reward |
| --- | --- | --- | --- |
| `a04_pickaxe` | <ItemLink id="oalgocraft:bronze_pickaxe" /> | 3 bronze + 2 stick | 6x <ItemLink id="bronze:tin_ingot" />, 73 XP |
| `a04_axe` | <ItemLink id="oalgocraft:bronze_axe" /> | 3 bronze + 2 stick | 2x <ItemLink id="minecraft:lead" />, 60 XP |
| `a04_shovel` | <ItemLink id="oalgocraft:bronze_shovel" /> | 1 bronze + 2 stick | **8x <ItemLink id="minecraft:honeycomb" />**, 58 XP |
| `a04_hoe` | <ItemLink id="oalgocraft:bronze_hoe" /> | 2 bronze + 2 stick | **4x <ItemLink id="minecraft:honeycomb" />**, 58 XP |

> **Free honeycomb head-start!** Crafting `a04_shovel` and `a04_hoe` hands you **12 <ItemLink id="minecraft:honeycomb" />** — enough to satisfy both `a04_step_beehive` and `a04_step_honey` while iron shears stay sealed!

<Row gap="8">
  <Column><RecipeFor id="oalgocraft:bronze_pickaxe" /></Column>
  <Column><RecipeFor id="oalgocraft:bronze_sword" /></Column>
</Row>

## Weapons: Sword & Optional Spear

- **`a04_sword` (mandatory):** Craft <ItemLink id="oalgocraft:bronze_sword" /> (2 bronze + 1 stick) — rewards 4x <ItemLink id="minecraft:honey_bottle" /> + 90 XP.
- **`a04_spear` (optional):** Craft <ItemLink id="oalgocraft:bronze_spear" /> (1 bronze + 2 stick) for safer reach against Umvuthi's Umvuthana followers.

Extra Bronze weapon styles and utility tools:

<ItemGrid>
  <ItemIcon id="oalgocraft:bronze_dagger" />
  <ItemIcon id="oalgocraft:bronze_greatsword" />
  <ItemIcon id="oalgocraft:bronze_halberd" />
  <ItemIcon id="oalgocraft:bronze_battle_axe" />
  <ItemIcon id="bronze:bronze_knife" />
  <ItemIcon id="bronze:bronze_sickle" />
</ItemGrid>

## Mandatory Bronze Armor Set (1/4 – 4/4)

Forge sequentially after `a04_axe` (**24 bronze ingots total**):

1. **`a04_helmet`** — <ItemLink id="oalgocraft:bronze_helmet" /> (5 bronze, 60 XP)
2. **`a04_chestplate`** — <ItemLink id="oalgocraft:bronze_chestplate" /> (8 bronze, 2x <ItemLink id="minecraft:honey_bottle" /> + 90 XP)
3. **`a04_leggings`** — <ItemLink id="oalgocraft:bronze_leggings" /> (7 bronze, 73 XP)
4. **`a04_boots`** — <ItemLink id="oalgocraft:bronze_boots" /> (4 bronze, **6x <ItemLink id="minecraft:gold_ingot" />** + 73 XP)

<RecipeFor id="oalgocraft:bronze_chestplate" />

Save 1 gold nugget (from 1 of the 6 gold ingots rewarded by `a04_boots`) for crafting <ItemLink id="oalgocraft:relic_bronze" />! Completing `a04_sword` and `a04_boots` unlocks **Umvuthi, the Sunbird** (`05_exploration_boss.md`).

**Next:** [4. Apiaries, Bumblezone & Candles](04_workshops.md)
