---
navigation:
  title: 4. Campo e Sopravvivenza
  parent: index.md
  position: 40
  icon: minecraft:crafting_table
item_ids:
  - minecraft:crafting_table
  - minecraft:gravel
  - minecraft:oak_log
  - minecraft:leather
  - minecraft:bone
  - minecraft:baked_potato
  - minecraft:barrel
  - comforts:sleeping_bag_white
---

# Campo Base e Passi di Sopravvivenza

Dopo aver modellato il blocco d'osso (`a01_research`), completa i cinque passi obbligatori per rendere stabile la tua prima base prima di sfidare il Devastatore.

## Passi Obbligatori (1/5 – 5/5)

### `a01_step_workbench` — Passo 1/5: Allestisci un banco da lavoro
Crea 1x <ItemLink id="minecraft:crafting_table" /> (34 XP). Portane sempre uno di scorta in viaggio: tutti gli utensili Primitivi e la reliquia richiedono la griglia 3x3.

### `a01_step_flint` — Passo 2/5: Setaccia la ghiaia per la selce
Raccogli 16x <ItemLink id="minecraft:gravel" /> (ricompensa 6x <ItemLink id="minecraft:apple" /> + 34 XP). Conserva sempre ghiaia extra in un barile per ricavare rapidamente selce d'emergenza.

### `a01_step_logs` — Passo 3/5: Accumula legname
Abbatti 32x <ItemLink id="minecraft:oak_log" /> (ricompensa 6x <ItemLink id="minecraft:apple" /> + 34 XP). Ripianta subito i <ItemLink id="minecraft:oak_sapling" /> per tenere legna e combustibile vicini al campo.

### `a01_step_hides` — Passo 4/5: Raccogli pelli
Ottieni 8x <ItemLink id="minecraft:leather" /> (ricompensa 6x <ItemLink id="minecraft:apple" /> + 34 XP). Le 6 pelli regalate da `a01_research` ti portano quasi al traguardo: bastano poche mucche o un baule per completare il passo.

### `a01_step_bones` — Passo 5/5: Raccogli ossa
Accumula 8x <ItemLink id="minecraft:bone" /> (ricompensa 4x <ItemLink id="minecraft:cooked_salmon" /> + 37 XP). Le ossa si trasformano in <ItemLink id="minecraft:bone_meal" /> per accelerare i campi, addomesticano i lupi e servono per i manici Primitivi.

<ItemGrid>
  <ItemIcon id="minecraft:crafting_table" />
  <ItemIcon id="minecraft:gravel" />
  <ItemIcon id="minecraft:oak_log" />
  <ItemIcon id="minecraft:leather" />
  <ItemIcon id="minecraft:bone" />
</ItemGrid>

## Migliorie Facoltative del Campo

Tre missioni facoltative molto utili fin da subito:

- **`a01_farm` — Cuoci razioni da campo:** prepara 8x <ItemLink id="minecraft:baked_potato" /> (ricompensa 16x <ItemLink id="minecraft:bone_meal" /> + 30 XP). **Cuocile su un <ItemLink id="minecraft:campfire" />!** Le fornaci di pietra si sbloccano nell'Età della Pietra (Età 2), mentre il falò cuoce 4 patate per volta senza consumare carburante.
- **`a01_storage` — Costruisci barili da campo:** crea 2x <ItemLink id="minecraft:barrel" /> (ricompensa 4x <ItemLink id="minecraft:hay_block" /> + 30 XP). I barili si aprono anche con blocchi solidi sopra, ideali nei rifugi stretti.
- **`a01_automation` — Crea un sacco a pelo:** costruisci 1x <ItemLink id="comforts:sleeping_bag_white" /> (ricompensa 12x <ItemLink id="minecraft:string" /> + 45 XP). Permette di saltare la notte in viaggio **senza sovrascrivere il punto di spawn** della tua base.

<Row gap="8">
  <Column><RecipeFor id="minecraft:barrel" /></Column>
  <Column><RecipeFor id="comforts:sleeping_bag_white" /></Column>
</Row>

**Avanti:** [5. Esplorazione e Prova del Devastatore](05_exploration_boss.md)
