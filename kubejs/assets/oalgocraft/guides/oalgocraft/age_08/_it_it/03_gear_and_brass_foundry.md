---
navigation:
  title: Equipaggiamento e Ottone
  parent: index.md
  position: 30
  icon: create:brass_ingot
item_ids:
  - oalgocraft:industrial_steel_pickaxe
  - oalgocraft:industrial_steel_axe
  - oalgocraft:industrial_steel_shovel
  - oalgocraft:industrial_steel_sword
  - oalgocraft:industrial_steel_spear
  - oalgocraft:industrial_steel_helmet
  - oalgocraft:industrial_steel_chestplate
  - oalgocraft:industrial_steel_leggings
  - oalgocraft:industrial_steel_boots
  - create:empty_blaze_burner
  - create:blaze_burner
  - create:brass_ingot
  - create:precision_mechanism
---

# 3. Equipaggiamento e Ottone

L'ottone (già sbloccato nell'**Età 6**!) alimenta la parte intelligente di Create: imbuti filtrati, deployer, assemblatori meccanici e **Meccanismi di Precisione**. Prima di espandere il complesso industriale, forgia utensili e armatura in Acciaio Industriale per affrontare al sicuro la Camera di Ferro.

## Utensili e Armi Obbligatorie

| Missione | Oggetto | Note |
|---|---|---|
| **Piccone d'Acciaio Industriale** | <ItemLink id="oalgocraft:industrial_steel_pickaxe" /> | 3 acciaio industriale + 2 bastoni |
| **Ascia d'Acciaio Industriale** | <ItemLink id="oalgocraft:industrial_steel_axe" /> | 3 acciaio industriale + 2 bastoni |
| **Pala d'Acciaio Industriale** | <ItemLink id="oalgocraft:industrial_steel_shovel" /> | 1 acciaio industriale + 2 bastoni |
| **Zappa d'Acciaio Industriale** | <ItemLink id="oalgocraft:industrial_steel_hoe" /> | 2 acciaio industriale + 2 bastoni |
| **Spada d'Acciaio Industriale** | <ItemLink id="oalgocraft:industrial_steel_sword" /> | 2 acciaio industriale + 1 bastone |
| **Lancia d'Acciaio Industriale** *(fac.)* | <ItemLink id="oalgocraft:industrial_steel_spear" /> | Portata extra nei corridoi |

## Armatura Completa Obbligatoria

<ItemGrid>
  <ItemIcon id="oalgocraft:industrial_steel_helmet" />
  <ItemIcon id="oalgocraft:industrial_steel_chestplate" />
  <ItemIcon id="oalgocraft:industrial_steel_leggings" />
  <ItemIcon id="oalgocraft:industrial_steel_boots" />
</ItemGrid>

- **Elmo d'Acciaio Industriale** — <ItemLink id="oalgocraft:industrial_steel_helmet" /> (5 lingotti)
- **Corazza d'Acciaio Industriale** — <ItemLink id="oalgocraft:industrial_steel_chestplate" /> (8 lingotti)
- **Gambali d'Acciaio Industriale** — <ItemLink id="oalgocraft:industrial_steel_leggings" /> (7 lingotti)
- **Stivali d'Acciaio Industriale** — <ItemLink id="oalgocraft:industrial_steel_boots" /> (4 lingotti)

<RecipeFor id="oalgocraft:industrial_steel_chestplate" />

> **Costo totale:** **35** lingotti d'acciaio industriale per utensili obbligatori (9), spada (2) e armatura (24), più **4** per la Reliquia = **39** (**40** con la lancia facoltativa).

## Passi Obbligatori per l'Ottone

### Passo — Cattura un bruciatore blaze (Create 5/6)

1. Sbloccato dopo la **Pressa Meccanica**: crea un <ItemLink id="create:empty_blaze_burner" /> con **4 fogli di ferro laminati** e **1 blocco di netherrack**.
   <RecipeFor id="create:empty_blaze_burner" />
2. Vai nel **Nether** e fai **Tasto destro** su un **Blaze** in una Fortezza del Nether (o sul suo spawner!) per catturare un <ItemLink id="create:blaze_burner" />.
3. Posizionalo sotto un <ItemLink id="create:basin" /> (**5 Lega di Andesite**) con un <ItemLink id="create:mechanical_mixer" /> motorizzato montato 2 blocchi sopra.

### Passo — Cola lingotti d'ottone (Create 6/6)

Alimenta il bruciatore con carbone (fiamma arancione, **riscaldato**), inserisci quantità uguali di <ItemLink id="minecraft:copper_ingot" /> e <ItemLink id="create:zinc_ingot" /> nel bacino e aziona il miscelatore per ottenere **8** <ItemLink id="create:brass_ingot" />!

<RecipeFor id="create:brass_ingot" />

> **Sblocco successivo:** Lamina l'ottone in <ItemLink id="create:brass_sheet" />, crea i <ItemLink id="create:brass_casing" /> e fai passare un foglio d'oro sotto i **Deployer** (ingranaggio → ingranaggio grande → pepita di ferro × 5 cicli) per il tuo primo <ItemLink id="create:precision_mechanism" />! *(4 Meccanismi ti vengono regalati anche sconfiggendo il Ferrous Wroughtnaut!)*

## Prossimo Passo

Espandi le linee automatiche e costruisci la tua rete ferroviaria in [Automazione Create e Treni](04_create_automation_and_rails.md).
