---
navigation:
  title: 2. Pietra e Ricerca
  parent: index.md
  position: 20
  icon: minecraft:stone
item_ids:
  - minecraft:stone
  - minecraft:smooth_stone
  - minecraft:cobblestone
  - minecraft:brick
  - minecraft:glass
---

# Pietra Temprata e Pietra Liscia

In OalgoCraft l'equipaggiamento **di Pietra** si forgia con **<ItemLink id="minecraft:stone" /> cotta in fornace**, non con semplice pietrisco. Prepara subito una batteria di fornaci.

## `a02_signature_material` — Ottieni la pietra temprata

<Row gap="6" alignItems="center">
  <ItemImage id="minecraft:stone" scale="1.5" />
  <Column>
    **Requisito:** 4x <ItemLink id="minecraft:stone" /><br />
    **Ricompense:** 16x <ItemLink id="minecraft:brick" /> + 60 XP
  </Column>
</Row>

Scava <ItemLink id="minecraft:cobblestone" /> e fondilo in una <ItemLink id="minecraft:furnace" /> per ottenere <ItemLink id="minecraft:stone" /> temprata. I **16 pezzi di carbone** di `a02_field_kit` bastano per cuocere più di due stack completi!

- **Quanta cuocerne:** utensili, spada, armatura e <ItemLink id="oalgocraft:relic_stone" /> richiedono circa **42 blocchi di pietra**, più quelli per ricerca e mattoni. Cuocine subito uno stack da 64.
- **Tagliapietre:** affianca un <ItemLink id="minecraft:stonecutter" /> alla fornace per scale, muretti e lastre senza sprechi.

## `a02_research` — Cuoci la pietra liscia

<Row gap="6" alignItems="center">
  <ItemImage id="minecraft:smooth_stone" scale="1.5" />
  <Column>
    **Requisito:** 4x <ItemLink id="minecraft:smooth_stone" /><br />
    **Ricompense:** 12x <ItemLink id="minecraft:glass" /> + 65 XP
  </Column>
</Row>

Rifondi una seconda volta la <ItemLink id="minecraft:stone" /> per ricavare <ItemLink id="minecraft:smooth_stone" />. Questo passo sblocca i 5 obiettivi delle officine (`04_workshops.md`) e il tavolo da cartografia.

<RecipeFor id="minecraft:smooth_stone" />

### Schema di Doppia Cottura

| Ingresso | Uscita in Fornace | Utilizzo |
| --- | --- | --- |
| <ItemLink id="minecraft:cobblestone" /> | <ItemLink id="minecraft:stone" /> | Utensili, armatura, <ItemLink id="minecraft:stone_bricks" />, <ItemLink id="oalgocraft:relic_stone" /> |
| <ItemLink id="minecraft:stone" /> | <ItemLink id="minecraft:smooth_stone" /> | `a02_research`, lastre lisce, altiforni futuri |
| <ItemLink id="minecraft:sand" /> | <ItemLink id="minecraft:glass" /> | Finestre, ampolle e serre |

**Livello di scavo:** il <ItemLink id="oalgocraft:stone_pickaxe" /> sale al **grado 1**, aprendo l'estrazione di rame e stagno nell'**Età 3 (Rame)**.

**Avanti:** [3. Utensili, Armi e Armatura di Pietra](03_gear.md)
