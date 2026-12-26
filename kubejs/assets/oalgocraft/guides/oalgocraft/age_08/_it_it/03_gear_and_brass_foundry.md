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

L'ottone sblocca la metà intelligente di Create: imbuti filtrati, deployer, assemblatori meccanici e **Meccanismi di Precisione**. Forgia prima utensili e armatura in Acciaio Industriale per entrare protetto nel Nether e nella Camera di Ferro.

## Utensili e Armi Obbligatorie

| Missione | Oggetto | Note |
|---|---|---|
| `a08_pickaxe` | <ItemLink id="oalgocraft:industrial_steel_pickaxe" /> | 3 acciaio industriale + 2 bastoni |
| `a08_axe` | <ItemLink id="oalgocraft:industrial_steel_axe" /> | 3 acciaio industriale + 2 bastoni |
| `a08_shovel` | <ItemLink id="oalgocraft:industrial_steel_shovel" /> | 1 acciaio industriale + 2 bastoni |
| `a08_hoe` | <ItemLink id="oalgocraft:industrial_steel_hoe" /> | 2 acciaio industriale + 2 bastoni |
| `a08_sword` | <ItemLink id="oalgocraft:industrial_steel_sword" /> | 2 acciaio industriale + 1 bastone |
| `a08_spear` *(fac.)* | <ItemLink id="oalgocraft:industrial_steel_spear" /> | Portata extra nei corridoi |

## Armatura Completa Obbligatoria

<ItemGrid>
  <ItemIcon id="oalgocraft:industrial_steel_helmet" />
  <ItemIcon id="oalgocraft:industrial_steel_chestplate" />
  <ItemIcon id="oalgocraft:industrial_steel_leggings" />
  <ItemIcon id="oalgocraft:industrial_steel_boots" />
</ItemGrid>

- `a08_helmet` — <ItemLink id="oalgocraft:industrial_steel_helmet" /> (5 lingotti)
- `a08_chestplate` — <ItemLink id="oalgocraft:industrial_steel_chestplate" /> (8 lingotti)
- `a08_leggings` — <ItemLink id="oalgocraft:industrial_steel_leggings" /> (7 lingotti)
- `a08_boots` — <ItemLink id="oalgocraft:industrial_steel_boots" /> (4 lingotti)

<RecipeFor id="oalgocraft:industrial_steel_chestplate" />

## Passi Obbligatori per l'Ottone

### Passo — Cattura un bruciatore blaze (`a08_step_brass`)

1. Crea un <ItemLink id="create:empty_blaze_burner" /> con fogli di ferro e netherrack.
   <RecipeFor id="create:empty_blaze_burner" />
2. Vai nel **Nether** e fai **Tasto destro** su un **Blaze** (o sul suo spawner!) per catturare un <ItemLink id="create:blaze_burner" />.
3. Posizionalo sotto un <ItemLink id="create:basin" /> con un <ItemLink id="create:mechanical_mixer" /> montato 2 blocchi sopra.

### Passo — Crea l'ottone (`a08_step_coke_brick`)

Alimenta il bruciatore con carbone (fiamma arancione, **riscaldato**), inserisci quantità uguali di <ItemLink id="minecraft:copper_ingot" /> e <ItemLink id="create:zinc_ingot" /> nel bacino e aziona il miscelatore per ottenere **8** <ItemLink id="create:brass_ingot" />!

<RecipeFor id="create:brass_ingot" />

> **Sblocco successivo:** Lamina l'ottone in <ItemLink id="create:brass_sheet" />, crea i <ItemLink id="create:brass_casing" /> e fai passare un foglio d'oro sotto i **Deployer** (ingranaggio → ingranaggio grande → pepita di ferro × 5 cicli) per il tuo primo <ItemLink id="create:precision_mechanism" />! *(4 Meccanismi ti vengono regalati anche sconfiggendo il Ferrous Wroughtnaut!)*

## Prossimo Passo

Espandi le linee automatiche e costruisci la tua rete ferroviaria in [Automazione Create e Treni](04_create_automation_and_rails.md).
