---
navigation:
  title: 3. Copper Gear
  parent: index.md
  position: 30
  icon: oalgocraft:copper_pickaxe
item_ids:
  - oalgocraft:copper_pickaxe
  - oalgocraft:copper_axe
  - oalgocraft:copper_shovel
  - oalgocraft:copper_hoe
  - oalgocraft:copper_sword
  - oalgocraft:copper_spear
  - oalgocraft:copper_helmet
  - oalgocraft:copper_chestplate
  - oalgocraft:copper_leggings
  - oalgocraft:copper_boots
---

# Copper Tools, Weapons & Armor

Every **Copper** tool and armor piece uses **<ItemLink id="minecraft:copper_ingot" />** (`#c:ingots/copper`) paired with **<ItemLink id="minecraft:stick" />** handles.

## Mandatory Tools

All four tools unlock directly from **`a03_signature_material`**:

| Quest | Item | Cost | Reward |
| --- | --- | --- | --- |
| `a03_pickaxe` | <ItemLink id="oalgocraft:copper_pickaxe" /> | 3 copper + 2 stick | 8x <ItemLink id="minecraft:raw_copper" />, 61 XP |
| `a03_axe` | <ItemLink id="oalgocraft:copper_axe" /> | 3 copper + 2 stick | 4x <ItemLink id="minecraft:copper_ingot" />, 50 XP |
| `a03_shovel` | <ItemLink id="oalgocraft:copper_shovel" /> | 1 copper + 2 stick | 16x <ItemLink id="minecraft:gravel" />, 48 XP |
| `a03_hoe` | <ItemLink id="oalgocraft:copper_hoe" /> | 2 copper + 2 stick | 8x <ItemLink id="minecraft:gravel" />, 48 XP |

<Row gap="8">
  <Column><RecipeFor id="oalgocraft:copper_pickaxe" /></Column>
  <Column><RecipeFor id="oalgocraft:copper_sword" /></Column>
</Row>

## Weapons: Sword & Optional Spear

- **`a03_sword` (mandatory):** Craft <ItemLink id="oalgocraft:copper_sword" /> (2 copper + 1 stick) — rewards 8x <ItemLink id="minecraft:cooked_salmon" /> + 75 XP.
- **`a03_spear` (optional):** Craft <ItemLink id="oalgocraft:copper_spear" /> (1 copper + 2 stick) for safer reach against Guardians underwater and cave skeletons.

Bonus Copper weapon profiles available with the same materials:

<ItemGrid>
  <ItemIcon id="oalgocraft:copper_dagger" />
  <ItemIcon id="oalgocraft:copper_greatsword" />
  <ItemIcon id="oalgocraft:copper_halberd" />
  <ItemIcon id="oalgocraft:copper_battle_axe" />
</ItemGrid>

## Mandatory Copper Armor Set (1/4 – 4/4)

Forge sequentially after `a03_axe` (**24 copper ingots total**):

1. **`a03_helmet`** — <ItemLink id="oalgocraft:copper_helmet" /> (5 copper, 50 XP)
2. **`a03_chestplate`** — <ItemLink id="oalgocraft:copper_chestplate" /> (8 copper, 4x <ItemLink id="minecraft:cooked_salmon" /> + 75 XP)
3. **`a03_leggings`** — <ItemLink id="oalgocraft:copper_leggings" /> (7 copper, 61 XP)
4. **`a03_boots`** — <ItemLink id="oalgocraft:copper_boots" /> (4 copper, 12x <ItemLink id="minecraft:lapis_lazuli" /> + 61 XP)

<RecipeFor id="oalgocraft:copper_chestplate" />

Notice `a03_boots` grants **12 <ItemLink id="minecraft:lapis_lazuli" />** — set at least 1 aside for crafting <ItemLink id="oalgocraft:relic_copper" />! Completing `a03_sword` and `a03_boots` unlocks the **Elder Guardian** boss quest (`05_exploration_boss.md`).

**Next:** [4. Metalwork, Archaeology & Rich Soil](04_workshops.md)
