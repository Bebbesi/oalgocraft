---
navigation:
  title: 2. Voltaic Alloy & Gear
  parent: index.md
  position: 20
  icon: oalgocraft:voltaic_alloy_ingot
item_ids:
  - oalgocraft:voltaic_alloy_ingot
  - oalgocraft:voltaic_pickaxe
  - oalgocraft:voltaic_axe
  - oalgocraft:voltaic_shovel
  - oalgocraft:voltaic_hoe
  - oalgocraft:voltaic_sword
  - oalgocraft:voltaic_spear
  - oalgocraft:voltaic_helmet
  - oalgocraft:voltaic_chestplate
  - oalgocraft:voltaic_leggings
  - oalgocraft:voltaic_boots
---

# 2. Voltaic Alloy & Gear

## Secure Voltaic Alloy (`a09_signature_material`)

**Voltaic Alloy** is the signature crafting tier of the Electrical Age. Collect **4x <ItemLink id="oalgocraft:voltaic_alloy_ingot" />** to open your entire tool and armor tree (this quest also grants **12x <ItemLink id="refinedstorage:silicon" />**).

Each ingot crafts in a normal 3×3 workbench using **4 copper ingots** (`#c:ingots/copper`), **2 gold ingots**, and **1 redstone dust**:

```text
[ Copper ] [  Gold  ] [ Copper ]
[  Empty ] [Redstone] [  Empty ]
[ Copper ] [  Gold  ] [ Copper ]
```

<RecipeFor id="oalgocraft:voltaic_alloy_ingot" fallbackText="Craft Voltaic Alloy from 4 copper ingots, 2 gold ingots, and 1 redstone." />

*Plan ahead:* You need **34 ingots** for all mandatory tools and armor, plus **4 more** for the Electrical Relic and **4** for the Age 9 Attunement sigil (**42+ ingots total**).

## Mandatory Tools & Combat Kit

Craft all four tools plus your sword:

| Quest | Item | Notes |
| --- | --- | --- |
| `a09_pickaxe` | <ItemLink id="oalgocraft:voltaic_pickaxe" /> | Unlocks `a09_sword`; rewards 4x energized steel |
| `a09_axe` | <ItemLink id="oalgocraft:voltaic_axe" /> | Unlocks armor line & `a09_storage`; rewards 2x <ItemLink id="oritech:adamant_ingot" /> |
| `a09_shovel` | <ItemLink id="oalgocraft:voltaic_shovel" /> | Fast earth clearing; rewards 8x RS silicon |
| `a09_hoe` | <ItemLink id="oalgocraft:voltaic_hoe" /> | Fast farmland prep; rewards 4x RS silicon |
| `a09_sword` | <ItemLink id="oalgocraft:voltaic_sword" /> | Required for the Forgotten Guardian trial; rewards 12x golden carrots |

<ItemGrid>
  <ItemIcon id="oalgocraft:voltaic_pickaxe" />
  <ItemIcon id="oalgocraft:voltaic_axe" />
  <ItemIcon id="oalgocraft:voltaic_shovel" />
  <ItemIcon id="oalgocraft:voltaic_hoe" />
  <ItemIcon id="oalgocraft:voltaic_sword" />
  <ItemIcon id="oalgocraft:voltaic_spear" />
</ItemGrid>

### Optional Weapons & Rations

- **Voltaic Alloy Spear (`a09_spear`, optional):** Extra reach for narrow Undergarden Catacomb corridors.
- Other craftable Voltaic melee variants: <ItemLink id="oalgocraft:voltaic_dagger" />, <ItemLink id="oalgocraft:voltaic_greatsword" />, <ItemLink id="oalgocraft:voltaic_halberd" />, and <ItemLink id="oalgocraft:voltaic_battle_axe" />.
- **Stock grid-operator meals (`a09_farm`, optional):** Keep **16x <ItemLink id="minecraft:golden_carrot" />** stocked to maximize Nourished diet buffs before heading into boss fights (rewards 2x <ItemLink id="powah:crystal_blazing" />).

## Mandatory Armor Set

Build all four pieces in sequence (`a09_axe` -> helmet -> chestplate -> leggings -> boots):

<ItemGrid>
  <ItemIcon id="oalgocraft:voltaic_helmet" />
  <ItemIcon id="oalgocraft:voltaic_chestplate" />
  <ItemIcon id="oalgocraft:voltaic_leggings" />
  <ItemIcon id="oalgocraft:voltaic_boots" />
</ItemGrid>

- **<ItemLink id="oalgocraft:voltaic_helmet" />** (`a09_helmet`)
- **<ItemLink id="oalgocraft:voltaic_chestplate" />** (`a09_chestplate`) — rewards 6x golden carrots
- **<ItemLink id="oalgocraft:voltaic_leggings" />** (`a09_leggings`)
- **<ItemLink id="oalgocraft:voltaic_boots" />** (`a09_boots`) — **Important!** Rewards **4x <ItemLink id="enderio:energetic_alloy_ingot" />**, which directly satisfies `a09_research` even before you finish building your Ender IO Alloy Smelter.

**Tip:** Enchant your armor with Protection IV and Feather Falling before entering either the Voltaic Wastes canyons or the Undergarden Catacombs.
