---
navigation:
  title: 4. Apiari e Bumblezone
  parent: index.md
  position: 40
  icon: productivebees:advanced_oak_beehive
item_ids:
  - bronze:bronze_block
  - minecraft:beehive
  - minecraft:honeycomb
  - minecraft:honeycomb_block
  - productivebees:advanced_oak_beehive
  - productivebees:expansion_box_oak
  - ecologics:crab_claw
  - minecraft:candle
  - minecraft:pumpkin_pie
  - minecraft:barrel
---

# Apiari, Bumblezone e Candele

Dopo la fusione dello stagno (`a04_research`), accumula riserve di bronzo e avvia l'apiario di **Productive Bees**, aggirando con astuzia il blocco delle cesoie di ferro (Età 5).

## Passi Obbligatori (1/5 – 5/5)

### `a04_step_bronze_stock` — Passo 1/5: Compatta blocchi di bronzo
Crea 2x <ItemLink id="bronze:bronze_block" /> (18 lingotti, 70 XP) per tenere in ordine le scorte da usare in armi, reliquia o bardature.

### `a04_step_beehive` — Passo 2/5: Alleva api
Costruisci 1x <ItemLink id="minecraft:beehive" /> (6 assi + 3 <ItemLink id="minecraft:honeycomb" />; ricompensa 6x <ItemLink id="minecraft:emerald" /> + 70 XP) vicino ai fiori con un <ItemLink id="minecraft:campfire" /> acceso sotto per calmare le api.

### `a04_step_honey` — Passo 3/5: Raccogli favi di miele
Ottieni 8x <ItemLink id="minecraft:honeycomb" /> (ricompensa 6x <ItemLink id="minecraft:emerald" /> + 70 XP).

> **Senza cesoie di ferro (Età 5):** hai **due fonti sicure già nell'Età 4**:
> 1. **Ricompense missioni:** `a04_shovel` dà 8 favi, `a04_hoe` ne dà 4 e la facoltativa `a04_storage` ben 16!
> 2. **Il Bumblezone:** lancia una <ItemLink id="minecraft:ender_pearl" /> contro un alveare per entrare nella dimensione, scava i <ItemLink id="minecraft:honeycomb_block" /> e scomponili in **4 <ItemLink id="minecraft:honeycomb" /> ciascuno**.

### `a04_step_bee_hive_upgrade` — Passo 4/5: Costruisci un alveare avanzato
Forgia 1x <ItemLink id="productivebees:advanced_oak_beehive" /> (ricompensa 6x <ItemLink id="minecraft:emerald" /> + 70 XP).

> **Trucco fondamentale nell'Età 4:** la ricetta richiede uno strumento `#c:tools/shear`. Finché le cesoie di ferro restano sigillate (Età 5), inserisci nello slot una **<ItemLink id="ecologics:crab_claw" />** (Età 1, dai granchi del cocco sulle spiagge)! *(Nota: funziona perfettamente nella ricetta, anche se non tosa direttamente gli alveari.)*

### `a04_step_lantern` — Passo 5/5: Crea candele di cera d'api
Modella 8x <ItemLink id="minecraft:candle" /> (1 favo + 1 spago; ricompensa 4x <ItemLink id="minecraft:honeycomb_block" /> + 73 XP). Raggruppane fino a quattro per illuminare con stile apiari e sale di scambio.

<Row gap="8">
  <Column><RecipeFor id="minecraft:beehive" /></Column>
  <Column><RecipeFor id="minecraft:candle" /></Column>
</Row>

## Migliorie Facoltative

- **`a04_farm` — Prepara torte della gilda:** sforna 4x <ItemLink id="minecraft:pumpkin_pie" /> (ricompensa 6x <ItemLink id="minecraft:emerald" /> + 60 XP).
- **`a04_storage` — Costruisci barili di scorte:** crea 4x <ItemLink id="minecraft:barrel" /> (ricompensa **16x <ItemLink id="minecraft:honeycomb" />** + 60 XP!).
- **`a04_automation` — Aggiungi una scatola d'espansione:** costruisci 1x <ItemLink id="productivebees:expansion_box_oak" /> (ricompensa 16x <ItemLink id="minecraft:glass_bottle" /> + 90 XP) e posala sopra il tuo <ItemLink id="productivebees:advanced_oak_beehive" /> per aumentare capienza e potenziamenti — più avanti abbinala a <ItemLink id="productivebees:centrifuge" /> e <ItemLink id="productivebees:feeder" />!

<ItemGrid>
  <ItemIcon id="bronze:bronze_block" />
  <ItemIcon id="minecraft:beehive" />
  <ItemIcon id="productivebees:advanced_oak_beehive" />
  <ItemIcon id="productivebees:expansion_box_oak" />
  <ItemIcon id="minecraft:candle" />
</ItemGrid>

**Avanti:** [5. Il Bumblezone e Prova di Umvuthi](05_exploration_boss.md)
