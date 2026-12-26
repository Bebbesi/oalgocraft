---
navigation:
  title: 3. Equipaggiamento di Rame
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

# Utensili, Armi e Armatura di Rame

Tutto il set **di Rame** si forgia con **<ItemLink id="minecraft:copper_ingot" />** (`#c:ingots/copper`) e manici in **<ItemLink id="minecraft:stick" />**.

## Utensili Obbligatori

Dipendono tutti direttamente da **`a03_signature_material`**:

| Missione | Oggetto | Costo | Ricompensa |
| --- | --- | --- | --- |
| `a03_pickaxe` | <ItemLink id="oalgocraft:copper_pickaxe" /> | 3 rame + 2 bastoni | 8x <ItemLink id="minecraft:raw_copper" />, 61 XP |
| `a03_axe` | <ItemLink id="oalgocraft:copper_axe" /> | 3 rame + 2 bastoni | 4x <ItemLink id="minecraft:copper_ingot" />, 50 XP |
| `a03_shovel` | <ItemLink id="oalgocraft:copper_shovel" /> | 1 rame + 2 bastoni | 16x <ItemLink id="minecraft:gravel" />, 48 XP |
| `a03_hoe` | <ItemLink id="oalgocraft:copper_hoe" /> | 2 rame + 2 bastoni | 8x <ItemLink id="minecraft:gravel" />, 48 XP |

<Row gap="8">
  <Column><RecipeFor id="oalgocraft:copper_pickaxe" /></Column>
  <Column><RecipeFor id="oalgocraft:copper_sword" /></Column>
</Row>

## Armi: Spada e Lancia Facoltativa

- **`a03_sword` (obbligatoria):** forgia <ItemLink id="oalgocraft:copper_sword" /> (2 rame + 1 bastone) — ricompensa 8x <ItemLink id="minecraft:cooked_salmon" /> + 75 XP.
- **`a03_spear` (facoltativa):** forgia <ItemLink id="oalgocraft:copper_spear" /> (1 rame + 2 bastoni) per mantenere le distanze dai Guardiani sott'acqua.

Varianti aggiuntive forgiabili con lo stesso metallo:

<ItemGrid>
  <ItemIcon id="oalgocraft:copper_dagger" />
  <ItemIcon id="oalgocraft:copper_greatsword" />
  <ItemIcon id="oalgocraft:copper_halberd" />
  <ItemIcon id="oalgocraft:copper_battle_axe" />
</ItemGrid>

## Set d'Armatura di Rame (1/4 – 4/4)

Da forgiare in ordine dopo `a03_axe` (**24 lingotti di rame in totale**):

1. **`a03_helmet`** — <ItemLink id="oalgocraft:copper_helmet" /> (5 rame, 50 XP)
2. **`a03_chestplate`** — <ItemLink id="oalgocraft:copper_chestplate" /> (8 rame, 4x <ItemLink id="minecraft:cooked_salmon" /> + 75 XP)
3. **`a03_leggings`** — <ItemLink id="oalgocraft:copper_leggings" /> (7 rame, 61 XP)
4. **`a03_boots`** — <ItemLink id="oalgocraft:copper_boots" /> (4 rame, 12x <ItemLink id="minecraft:lapis_lazuli" /> + 61 XP)

<RecipeFor id="oalgocraft:copper_chestplate" />

Tieni da parte almeno 1 dei **12 <ItemLink id="minecraft:lapis_lazuli" />** di `a03_boots` per forgiare <ItemLink id="oalgocraft:relic_copper" />! Completare `a03_sword` e `a03_boots` sblocca lo scontro con il **Guardiano antico** (`05_exploration_boss.md`).

**Avanti:** [4. Officine, Archeologia e Terreno Fertile](04_workshops.md)
