---
navigation:
  title: 3. Primitive Gear
  parent: index.md
  position: 30
  icon: oalgocraft:primitive_pickaxe
item_ids:
  - oalgocraft:primitive_pickaxe
  - oalgocraft:primitive_axe
  - oalgocraft:primitive_shovel
  - oalgocraft:primitive_hoe
  - oalgocraft:primitive_sword
  - oalgocraft:primitive_spear
  - oalgocraft:primitive_helmet
  - oalgocraft:primitive_chestplate
  - oalgocraft:primitive_leggings
  - oalgocraft:primitive_boots
---

# Primitive Tools, Weapons & Armor

All OalgoCraft **Primitive** equipment is forged on a crafting table using **<ItemLink id="minecraft:flint" />** for the heads/plates and **<ItemLink id="minecraft:bone" />** (not wooden sticks!) for tool and weapon handles.

## Mandatory Tools

Craft all four core tools to unlock combat, armor, and faster camp expansion:

| Quest | Item | Material Cost | Reward |
| --- | --- | --- | --- |
| `a01_pickaxe` | <ItemLink id="oalgocraft:primitive_pickaxe" /> | 3 flint + 2 bone | 8x <ItemLink id="minecraft:torch" />, 37 XP |
| `a01_axe` | <ItemLink id="oalgocraft:primitive_axe" /> | 3 flint + 2 bone | 8x <ItemLink id="minecraft:oak_log" />, 30 XP |
| `a01_shovel` | <ItemLink id="oalgocraft:primitive_shovel" /> | 1 flint + 2 bone | 16x <ItemLink id="minecraft:clay_ball" />, 28 XP |
| `a01_hoe` | <ItemLink id="oalgocraft:primitive_hoe" /> | 2 flint + 2 bone | 8x <ItemLink id="minecraft:clay_ball" />, 28 XP |

> **Tip:** Both `a01_pickaxe`, `a01_axe`, `a01_shovel`, and `a01_hoe` branch directly off **`a01_signature_material`**, so save your first 2 bones for the pickaxe and axe before anything else.

<Row gap="8">
  <Column><RecipeFor id="oalgocraft:primitive_pickaxe" /></Column>
  <Column><RecipeFor id="oalgocraft:primitive_sword" /></Column>
</Row>

## Weapons: Sword & Optional Spear

- **`a01_sword` (mandatory):** Craft <ItemLink id="oalgocraft:primitive_sword" /> (2 flint + 1 bone) — rewards 6x <ItemLink id="minecraft:cooked_beef" /> + 45 XP.
- **`a01_spear` (optional):** Craft <ItemLink id="oalgocraft:primitive_spear" /> (1 flint + 2 bone) for extra reach against skeletons and Ravager charges.

Want more fighting styles? These extra Primitive weapons are also craftable with flint and bone:

<ItemGrid>
  <ItemIcon id="oalgocraft:primitive_dagger" />
  <ItemIcon id="oalgocraft:primitive_greatsword" />
  <ItemIcon id="oalgocraft:primitive_halberd" />
  <ItemIcon id="oalgocraft:primitive_battle_axe" />
  <ItemIcon id="primity:buckler" />
</ItemGrid>

## Mandatory Primitive Armor Set (1/4 – 4/4)

After crafting `a01_axe`, forge all four armor pieces in sequence (**24 flint total**):

1. **`a01_helmet`** — <ItemLink id="oalgocraft:primitive_helmet" /> (5 flint, 30 XP)
2. **`a01_chestplate`** — <ItemLink id="oalgocraft:primitive_chestplate" /> (8 flint, 3x <ItemLink id="minecraft:cooked_beef" /> + 45 XP)
3. **`a01_leggings`** — <ItemLink id="oalgocraft:primitive_leggings" /> (7 flint, 37 XP)
4. **`a01_boots`** — <ItemLink id="oalgocraft:primitive_boots" /> (4 flint, 6x <ItemLink id="minecraft:leather" /> + 37 XP)

<RecipeFor id="oalgocraft:primitive_chestplate" />

Finishing `a01_sword` and `a01_boots` together unlocks the **Ravager** boss trial (`05_exploration_boss.md`).

**Next:** [4. Camp Workshops & Survival Steps](04_workshops.md)
