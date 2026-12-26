---
navigation:
  title: Ferro Battuto e Fucina
  parent: index.md
  position: 20
  icon: oalgocraft:wrought_iron_ingot
item_ids:
  - oalgocraft:wrought_iron_ingot
  - minecraft:iron_ingot
  - minecraft:iron_block
  - minecraft:anvil
  - minecraft:bucket
  - minecraft:blast_furnace
  - minecraft:hopper
---

# 2. Ferro Battuto e Fucina

Tutti gli utensili, le armi e le armature obbligatorie dell'Età 5 richiedono **Ferro Battuto**, ricavato raffinando ferro e carbone. Allestisci subito un angolo fucina stabile per non restare mai a secco.

## Miniere di Ferro e Diamanti

Nell'Età 5 si sbloccano il ferro e il diamante (`minecraft:raw_iron`, `minecraft:iron_ingot`, `minecraft:diamond`). Cerca il ferro attorno a **Y = 16** (o sulle vette montane) e i diamanti nello strato profondo di ardesia attorno a **Y = -58**. Raccogli anche <ItemLink id="minecraft:redstone" /> e <ItemLink id="minecraft:lapis_lazuli" /> per la reliquia e gli incantamenti futuri.

## Materiale Simbolo (`a05_signature_material`)

Raccogli **4** <ItemLink id="oalgocraft:wrought_iron_ingot" /> (si ottengono combinando **3** <ItemLink id="minecraft:iron_ingot" /> + **1** <ItemLink id="minecraft:coal" /> in griglia 2×2).

<RecipeFor id="oalgocraft:wrought_iron_ingot" />

Fondi molto ferro grezzo in anticipo: set completo, armatura e Reliquia dell'Età del Ferro richiedono insieme oltre **40** lingotti di ferro battuto.

## Riserve e Fasi della Fucina

Segui i passi obbligatori partendo da `a05_research`:

1. **Raffina barre di ferro (`a05_research`):** Mantieni una riserva di **8** <ItemLink id="minecraft:iron_ingot" />.
2. **Accumula blocchi di ferro (`a05_step_iron_block`):** Compatta **2** <ItemLink id="minecraft:iron_block" /> (`18` lingotti), indispensabili per l'incudine.
3. **Costruisci un'incudine (`a05_step_anvil`):** Forgia **1** <ItemLink id="minecraft:anvil" /> per riparare l'equipaggiamento e applicare libri incantati.
   <RecipeFor id="minecraft:anvil" />
4. **Trasporta acqua e lava (`a05_step_bucket`):** Forgia **2** <ItemLink id="minecraft:bucket" />. Usane uno per l'acqua (cadute sicure, ossidiana futura e attivazione del **portale dell'Aether**) e il secondo per trasportare lava.
   <RecipeFor id="minecraft:bucket" />
5. **Alza uno scudo (`a05_step_shield`):** Approfondito nel [Capitolo 3](03_tools_and_armor.md).
6. **Costruisci un altoforno (`a05_step_blast_furnace`):** Crea **1** <ItemLink id="minecraft:blast_furnace" /> con pietra liscia, ferro e una fornace.
   <RecipeFor id="minecraft:blast_furnace" />

> **Consiglio:** L'altoforno fonde i minerali a **velocità doppia**. Abbinalo a **4** <ItemLink id="minecraft:hopper" /> (missione facoltativa `a05_automation`) per automatizzare il carico dei minerali e lo scarico nei bauli!

## Elementi Chiave della Fucina

<ItemGrid>
  <ItemIcon id="minecraft:iron_ingot" />
  <ItemIcon id="oalgocraft:wrought_iron_ingot" />
  <ItemIcon id="minecraft:iron_block" />
  <ItemIcon id="minecraft:anvil" />
  <ItemIcon id="minecraft:bucket" />
  <ItemIcon id="minecraft:blast_furnace" />
  <ItemIcon id="minecraft:hopper" />
</ItemGrid>

## Prossimo Passo

Equipaggiati con il set completo in [Utensili, Scudo e Armatura](03_tools_and_armor.md).
