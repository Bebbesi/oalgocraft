---
navigation:
  title: Acciaio Arcano e Biblioteca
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

# 2. Acciaio Arcano e Biblioteca

I passi obbligatori del **Rinascimento** ruotano attorno a due stazioni: la **Biblioteca da Incantamento** e la **Camera d'Infusione**.

## Materiale Simbolo — Acciaio Arcano (`a07_signature_material`)

Forgia **4** <ItemLink id="oalgocraft:arcane_steel_ingot" /> (a croce: **2×** `#c:ingots/steel`, **1×** <ItemLink id="minecraft:amethyst_shard" />, **1×** <ItemLink id="minecraft:lapis_lazuli" />).

<RecipeFor id="oalgocraft:arcane_steel_ingot" />

Prepara molte scorte: set completo, **Sigillo di Sintonia** (4 lingotti) e **Reliquia del Rinascimento** (4 lingotti) richiedono insieme **48 lingotti** di Acciaio Arcano!

## Passi Obbligatori: Biblioteca e Fonte

1. **Studia l'incantamento (`a07_step_enchanting_table`):** Crea **1** <ItemLink id="minecraft:enchanting_table" /> (libro + 2 diamanti + 4 ossidiane).
   <RecipeFor id="minecraft:enchanting_table" />
2. **Costruisci una camera d'infusione (`a07_research`):** Crea **1** <ItemLink id="ars_nouveau:imbuement_chamber" /> con assi Archwood e oro.
   <RecipeFor id="ars_nouveau:imbuement_chamber" />
3. **Carica gemme della Fonte (`a07_step_imbuement`):** Inserisci **Lapislazzuli** o **Ametista** nella Camera d'Infusione per ottenere **2** <ItemLink id="ars_nouveau:source_gem" />.
   > **Consiglio:** La camera si ricarica da sola lentamente, ma accanto a un <ItemLink id="ars_nouveau:source_jar" /> pieno lavora molto più veloce!
4. **Riempi una biblioteca (`a07_step_bookshelves`):** Disponi **15** <ItemLink id="minecraft:bookshelf" /> attorno al tavolo lasciando **1 blocco d'aria vuoto** (niente tappeti o torce nello spazio!) per sbloccare il livello 30.
   <RecipeFor id="minecraft:bookshelf" />

*(I passi `a07_step_spell_book` e `a07_step_inscription` sono descritti nel [Capitolo 4](04_ars_nouveau_and_irons_spells.md)!)*

## Automazione Passiva della Fonte (`a07_automation`)

La missione facoltativa `a07_automation` installa un <ItemLink id="ars_nouveau:agronomic_sourcelink" /> vicino a un campo agricolo: ogni volta che le colture crescono, genera Fonte gratis nei vasi adiacenti!

<ItemGrid>
  <ItemIcon id="oalgocraft:arcane_steel_ingot" />
  <ItemIcon id="minecraft:enchanting_table" />
  <ItemIcon id="minecraft:bookshelf" />
  <ItemIcon id="ars_nouveau:imbuement_chamber" />
  <ItemIcon id="ars_nouveau:source_gem" />
  <ItemIcon id="ars_nouveau:agronomic_sourcelink" />
</ItemGrid>

## Prossimo Passo

Forgia il tuo set incantato in [Equipaggiamento Arcano](03_arcane_gear_and_armor.md).
