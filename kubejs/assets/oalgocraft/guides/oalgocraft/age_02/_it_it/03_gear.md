---
navigation:
  title: 3. Equipaggiamento di Pietra
  parent: index.md
  position: 30
  icon: oalgocraft:stone_pickaxe
item_ids:
  - oalgocraft:stone_pickaxe
  - oalgocraft:stone_axe
  - oalgocraft:stone_shovel
  - oalgocraft:stone_hoe
  - oalgocraft:stone_sword
  - oalgocraft:stone_spear
  - oalgocraft:stone_helmet
  - oalgocraft:stone_chestplate
  - oalgocraft:stone_leggings
  - oalgocraft:stone_boots
---

# Utensili, Armi e Armatura di Pietra

Chiuso il capitolo dei manici d'osso, ogni utensile **di Pietra** unisce **<ItemLink id="minecraft:stone" />** cotta in fornace a normali **<ItemLink id="minecraft:stick" />** di legno.

## Utensili Obbligatori

Tutti e quattro partono direttamente da **`a02_signature_material`**:

| Missione | Oggetto | Costo | Ricompensa |
| --- | --- | --- | --- |
| `a02_pickaxe` | <ItemLink id="oalgocraft:stone_pickaxe" /> | 3 pietra + 2 bastoni | 12x <ItemLink id="minecraft:coal" />, 49 XP |
| `a02_axe` | <ItemLink id="oalgocraft:stone_axe" /> | 3 pietra + 2 bastoni | 4x <ItemLink id="minecraft:cooked_porkchop" />, 40 XP |
| `a02_shovel` | <ItemLink id="oalgocraft:stone_shovel" /> | 1 pietra + 2 bastoni | 16x <ItemLink id="minecraft:sand" />, 38 XP |
| `a02_hoe` | <ItemLink id="oalgocraft:stone_hoe" /> | 2 pietra + 2 bastoni | 8x <ItemLink id="minecraft:sand" />, 38 XP |

<Row gap="8">
  <Column><RecipeFor id="oalgocraft:stone_pickaxe" /></Column>
  <Column><RecipeFor id="oalgocraft:stone_sword" /></Column>
</Row>

## Armi: Spada e Lancia Facoltativa

- **`a02_sword` (obbligatoria):** forgia <ItemLink id="oalgocraft:stone_sword" /> (2 pietra + 1 bastone) — ricompensa 6x <ItemLink id="minecraft:cooked_porkchop" /> + 60 XP.
- **`a02_spear` (facoltativa):** forgia <ItemLink id="oalgocraft:stone_spear" /> (1 pietra + 2 bastoni) per tenere a distanza vex, vindicatori e creeper.

Varianti extra e strumenti da cava disponibili nell'Età 2:

<ItemGrid>
  <ItemIcon id="oalgocraft:stone_dagger" />
  <ItemIcon id="oalgocraft:stone_greatsword" />
  <ItemIcon id="oalgocraft:stone_halberd" />
  <ItemIcon id="oalgocraft:stone_battle_axe" />
  <ItemIcon id="justhammers:stone_hammer" />
</ItemGrid>

> **Scorciatoia da minatore:** un <ItemLink id="justhammers:stone_hammer" /> scava tunnel 3x3 rapidissimi quando allarghi cantine o cerchi nuova pietra da cuocere.

## Set d'Armatura di Pietra (1/4 – 4/4)

Da forgiare in sequenza dopo `a02_axe` (**24 blocchi di pietra in totale**):

1. **`a02_helmet`** — <ItemLink id="oalgocraft:stone_helmet" /> (5 pietra, 40 XP)
2. **`a02_chestplate`** — <ItemLink id="oalgocraft:stone_chestplate" /> (8 pietra, 3x <ItemLink id="minecraft:cooked_porkchop" /> + 60 XP)
3. **`a02_leggings`** — <ItemLink id="oalgocraft:stone_leggings" /> (7 pietra, 49 XP)
4. **`a02_boots`** — <ItemLink id="oalgocraft:stone_boots" /> (4 pietra, 4x <ItemLink id="minecraft:golden_carrot" /> + 49 XP)

<RecipeFor id="oalgocraft:stone_chestplate" />

Completare `a02_sword` e `a02_boots` sblocca lo scontro con l'**Evocatore** (`05_exploration_boss.md`).

**Avanti:** [4. Officine del Villaggio e Nutrizione](04_workshops.md)
