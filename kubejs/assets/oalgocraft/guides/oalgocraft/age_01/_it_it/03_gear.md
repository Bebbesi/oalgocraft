---
navigation:
  title: 3. Equipaggiamento Primitivo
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

# Utensili, Armi e Armatura Primitivi

Tutto l'equipaggiamento **Primitivo** di OalgoCraft si costruisce al banco da lavoro usando **<ItemLink id="minecraft:flint" />** per lame e piastre e **<ItemLink id="minecraft:bone" />** (non bastoni di legno!) come manici.

## Utensili Obbligatori

Forgia i quattro attrezzi base per aprire combattimento, armatura e costruzione del campo:

| Missione | Oggetto | Costo | Ricompensa |
| --- | --- | --- | --- |
| `a01_pickaxe` | <ItemLink id="oalgocraft:primitive_pickaxe" /> | 3 selci + 2 ossa | 8x <ItemLink id="minecraft:torch" />, 37 XP |
| `a01_axe` | <ItemLink id="oalgocraft:primitive_axe" /> | 3 selci + 2 ossa | 8x <ItemLink id="minecraft:oak_log" />, 30 XP |
| `a01_shovel` | <ItemLink id="oalgocraft:primitive_shovel" /> | 1 selce + 2 ossa | 16x <ItemLink id="minecraft:clay_ball" />, 28 XP |
| `a01_hoe` | <ItemLink id="oalgocraft:primitive_hoe" /> | 2 selci + 2 ossa | 8x <ItemLink id="minecraft:clay_ball" />, 28 XP |

> **Consiglio:** tutti e quattro gli attrezzi dipendono da **`a01_signature_material`**. Destina le prime ossa a piccone e ascia per accelerare il resto della raccolta.

<Row gap="8">
  <Column><RecipeFor id="oalgocraft:primitive_pickaxe" /></Column>
  <Column><RecipeFor id="oalgocraft:primitive_sword" /></Column>
</Row>

## Armi: Spada e Lancia Facoltativa

- **`a01_sword` (obbligatoria):** forgia <ItemLink id="oalgocraft:primitive_sword" /> (2 selci + 1 osso) — ricompensa 6x <ItemLink id="minecraft:cooked_beef" /> + 45 XP.
- **`a01_spear` (facoltativa):** forgia <ItemLink id="oalgocraft:primitive_spear" /> (1 selce + 2 ossa) per tenere a distanza scheletri e cariche del Devastatore.

Puoi creare anche varianti aggiuntive con selce e osso per cambiare stile di lotta:

<ItemGrid>
  <ItemIcon id="oalgocraft:primitive_dagger" />
  <ItemIcon id="oalgocraft:primitive_greatsword" />
  <ItemIcon id="oalgocraft:primitive_halberd" />
  <ItemIcon id="oalgocraft:primitive_battle_axe" />
  <ItemIcon id="primity:buckler" />
</ItemGrid>

## Set d'Armatura Primitivo (1/4 – 4/4)

Dopo `a01_axe`, forgia tutti e quattro i pezzi in sequenza (**24 selci in totale**):

1. **`a01_helmet`** — <ItemLink id="oalgocraft:primitive_helmet" /> (5 selci, 30 XP)
2. **`a01_chestplate`** — <ItemLink id="oalgocraft:primitive_chestplate" /> (8 selci, 3x <ItemLink id="minecraft:cooked_beef" /> + 45 XP)
3. **`a01_leggings`** — <ItemLink id="oalgocraft:primitive_leggings" /> (7 selci, 37 XP)
4. **`a01_boots`** — <ItemLink id="oalgocraft:primitive_boots" /> (4 selci, 6x <ItemLink id="minecraft:leather" /> + 37 XP)

<RecipeFor id="oalgocraft:primitive_chestplate" />

Completare `a01_sword` e `a01_boots` sblocca lo scontro con il **Devastatore** (`05_exploration_boss.md`).

**Avanti:** [4. Campo Base e Passi di Sopravvivenza](04_workshops.md)
