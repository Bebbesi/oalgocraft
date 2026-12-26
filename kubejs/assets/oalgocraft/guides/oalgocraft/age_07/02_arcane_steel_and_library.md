---
navigation:
  title: Arcane Steel & Library
  parent: index.md
  position: 20
  icon: oalgocraft:arcane_steel_ingot
item_ids:
  - oalgocraft:arcane_steel_ingot
  - minecraft:enchanting_table
  - minecraft:bookshelf
  - ars_nouveau:imbuement_chamber
  - ars_nouveau:source_gem
  - ars_nouveau:agronomic_sourcelink
---

# 2. Arcane Steel & Library

Every mandatory **Renaissance** step flows through two hubs: your **Enchanting Library** and your **Imbuement Chamber**.

## Signature Material — Arcane Steel (`a07_signature_material`)

Craft **4** <ItemLink id="oalgocraft:arcane_steel_ingot" /> (cross pattern: **2×** `#c:ingots/steel`, **1×** <ItemLink id="minecraft:amethyst_shard" />, **1×** <ItemLink id="minecraft:lapis_lazuli" />).

<RecipeFor id="oalgocraft:arcane_steel_ingot" />

Plan ahead: a full gear set, the **Attunement Sigil** (4 ingots), and the **Renaissance Relic** (4 ingots) together take **48** Arcane Steel ingots!

## Mandatory Library & Source Steps

1. **Study Enchantment (`a07_step_enchanting_table`):** Craft **1** <ItemLink id="minecraft:enchanting_table" /> (book + 2 diamonds + 4 obsidian).
   <RecipeFor id="minecraft:enchanting_table" />
2. **Build an Imbuement Chamber (`a07_research`):** Craft **1** <ItemLink id="ars_nouveau:imbuement_chamber" /> from Archwood planks and gold ingots.
   <RecipeFor id="ars_nouveau:imbuement_chamber" />
3. **Charge Source Gems (`a07_step_imbuement`):** Right-click **Lapis Lazuli** or **Amethyst Shards** into your Imbuement Chamber to crystallize **2** <ItemLink id="ars_nouveau:source_gem" />.
   > **Tip:** It generates its own slow trickle of Source passively, or runs much faster with a filled <ItemLink id="ars_nouveau:source_jar" /> nearby!
4. **Fill a Library (`a07_step_bookshelves`):** Place **15** <ItemLink id="minecraft:bookshelf" /> around your enchanting table with a **1-block air gap** (no torches, carpets, or blocks in the gap!) to unlock full level-30 enchantments.
   <RecipeFor id="minecraft:bookshelf" />

*(Steps `a07_step_spell_book` and `a07_step_inscription` are covered in [Chapter 4](04_ars_nouveau_and_irons_spells.md)!)*

## Passive Source Automation (`a07_automation`)

Optional quest `a07_automation` installs an <ItemLink id="ars_nouveau:agronomic_sourcelink" /> next to your wheat/source-berry farm. Every time crops mature nearby, it feeds Source straight into adjacent Source Jars!

<ItemGrid>
  <ItemIcon id="oalgocraft:arcane_steel_ingot" />
  <ItemIcon id="minecraft:enchanting_table" />
  <ItemIcon id="minecraft:bookshelf" />
  <ItemIcon id="ars_nouveau:imbuement_chamber" />
  <ItemIcon id="ars_nouveau:source_gem" />
  <ItemIcon id="ars_nouveau:agronomic_sourcelink" />
</ItemGrid>

## Next Step

Craft your enchanted Arcane Steel kit in [Arcane Gear & Armor](03_arcane_gear_and_armor.md).
