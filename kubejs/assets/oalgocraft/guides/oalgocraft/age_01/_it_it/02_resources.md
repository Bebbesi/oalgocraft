---
navigation:
  title: 2. Risorse e Ricerca
  parent: index.md
  position: 20
  icon: minecraft:flint
item_ids:
  - minecraft:flint
  - minecraft:gravel
  - minecraft:bone
  - minecraft:bone_block
  - minecraft:feather
  - minecraft:leather
---

# Selce, Ossa e Risorse Chiave

I metalli non sono ancora lavorabili: la **selce** forma ogni lama e piastra, mentre le **ossa** fungono da manici robusti per tutto il grado Primitivo.

## `a01_signature_material` — Ottieni la selce

<Row gap="6" alignItems="center">
  <ItemImage id="minecraft:flint" scale="1.5" />
  <Column>
    **Requisito:** 4x <ItemLink id="minecraft:flint" /><br />
    **Ricompense:** 8x <ItemLink id="minecraft:feather" /> + 45 XP
  </Column>
</Row>

Segui fiumi, cime rocciose e coste per trovare banchi di <ItemLink id="minecraft:gravel" />. Scavandola puoi ottenere selce; se scarseggia, ripiazza e riscava i blocchi di ghiaia finché non si trasformano tutti.

- **Accumula scorte:** utensili, spada e armatura completi richiedono oltre **40 selci** (più altre 2 per <ItemLink id="oalgocraft:relic_primitive" />). Fai subito uno stack intero.
- **Utensili extra:** anche <ItemLink id="notreepunchingremastered:flint_knife" /> e <ItemLink id="simple_flint_tools:flinthatchet" /> accelerano la raccolta iniziale di legna e fibre.

## `a01_research` — Modella blocchi d'osso

<Row gap="6" alignItems="center">
  <ItemImage id="minecraft:bone_block" scale="1.5" />
  <Column>
    **Requisito:** 1x <ItemLink id="minecraft:bone_block" /><br />
    **Ricompense:** 6x <ItemLink id="minecraft:leather" /> + 50 XP
  </Column>
</Row>

**`a01_research`** sblocca i 5 passi di preparazione del campo (`04_workshops.md`) e le missioni facoltative di sacco a pelo e barca. Trasforma **3 <ItemLink id="minecraft:bone" />** in **9 <ItemLink id="minecraft:bone_meal" />** e compattale in un blocco d'osso.

<RecipeFor id="minecraft:bone_block" />

### Fonti Rapide di Materiali

| Risorsa | Fonte Migliore nell'Età 1 | Consiglio Pratico |
| --- | --- | --- |
| <ItemLink id="minecraft:flint" /> | <ItemLink id="minecraft:gravel" /> lungo i fiumi e le spiagge | Ripiazza i blocchi di ghiaia finché non danno selce |
| <ItemLink id="minecraft:bone" /> | Scheletri all'alba, rovine e fossili | Servono anche come manici per **tutti** gli utensili Primitivi |
| <ItemLink id="minecraft:leather" /> | Mucche, cavalli, lama e bauli nelle rovine | `a01_research` regala **6 pelli gratis** |
| <ItemLink id="minecraft:coal" /> | Vene superficiali di <ItemLink id="minecraft:coal_ore" /> | Usalo subito per torce contro raid e grotte |

**Grado di scavo:** il piccone Primitivo è di livello **0**, perfetto per carbone in superficie e ghiaia. Pietrisco, mattoni di pietra e minerali metallici arriveranno dall'**Età 2 (Pietra)** e dall'**Età 3 (Rame)**.

**Avanti:** [3. Utensili, Armi e Armatura Primitivi](03_gear.md)
