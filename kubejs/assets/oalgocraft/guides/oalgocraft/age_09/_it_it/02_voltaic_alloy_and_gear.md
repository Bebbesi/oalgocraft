---
navigation:
  title: 2. Lega Voltaica ed Equipaggiamento
  parent: index.md
  position: 20
  icon: oalgocraft:voltaic_alloy_ingot
item_ids:
  - oalgocraft:voltaic_alloy_ingot
  - oalgocraft:voltaic_pickaxe
  - oalgocraft:voltaic_axe
  - oalgocraft:voltaic_shovel
  - oalgocraft:voltaic_hoe
  - oalgocraft:voltaic_sword
  - oalgocraft:voltaic_spear
  - oalgocraft:voltaic_helmet
  - oalgocraft:voltaic_chestplate
  - oalgocraft:voltaic_leggings
  - oalgocraft:voltaic_boots
---

# 2. Lega Voltaica ed Equipaggiamento

## Ottieni la Lega Voltaica (`a09_signature_material`)

La **Lega Voltaica** è il materiale principale dell'Età Elettrica. Raccogli **4x <ItemLink id="oalgocraft:voltaic_alloy_ingot" />** per sbloccare utensili e armatura (in ricompensa ricevi anche **12x <ItemLink id="refinedstorage:silicon" />**).

Ogni lingotto si fabbrica nel normale banco 3×3 con **4 lingotti di rame** (`#c:ingots/copper`), **2 lingotti d'oro** e **1 polvere di pietrarossa**:

```text
[   Rame   ] [   Oro    ] [   Rame   ]
[  Vuoto   ] [Pietrarossa] [  Vuoto   ]
[   Rame   ] [   Oro    ] [   Rame   ]
```

<RecipeFor id="oalgocraft:voltaic_alloy_ingot" fallbackText="Forgia la Lega Voltaica con 4 rame, 2 oro e 1 pietrarossa." />

*Calcola bene le scorte:* servono **34 lingotti** per tutti gli utensili e i pezzi d'armatura obbligatori, più **4** per la Reliquia Elettrica e **4** per la Sintonizzazione dell'Età 9 (**42+ lingotti totali**).

## Utensili e Arma Obbligatori

Forgia tutti i cinque attrezzi principali:

| Missione | Oggetto | Note |
| --- | --- | --- |
| `a09_pickaxe` | <ItemLink id="oalgocraft:voltaic_pickaxe" /> | Sblocca la spada; premia con 4 acciaio energizzato |
| `a09_axe` | <ItemLink id="oalgocraft:voltaic_axe" /> | Apre armatura e `a09_storage`; premia con 2 <ItemLink id="oritech:adamant_ingot" /> |
| `a09_shovel` | <ItemLink id="oalgocraft:voltaic_shovel" /> | Scavo rapido di terra/sabbia; premia con 8 silicio RS |
| `a09_hoe` | <ItemLink id="oalgocraft:voltaic_hoe" /> | Prepara i campi; premia con 4 silicio RS |
| `a09_sword` | <ItemLink id="oalgocraft:voltaic_sword" /> | Richiesta per il Guardiano Dimenticato; premia con 12 carote d'oro |

<ItemGrid>
  <ItemIcon id="oalgocraft:voltaic_pickaxe" />
  <ItemIcon id="oalgocraft:voltaic_axe" />
  <ItemIcon id="oalgocraft:voltaic_shovel" />
  <ItemIcon id="oalgocraft:voltaic_hoe" />
  <ItemIcon id="oalgocraft:voltaic_sword" />
  <ItemIcon id="oalgocraft:voltaic_spear" />
</ItemGrid>

### Armi Facoltative e Razioni

- **Lancia in Lega Voltaica (`a09_spear`, facoltativa):** Offre portata extra nei corridoi stretti delle Catacombe dell'Undergarden.
- Altre varianti forgiabili: <ItemLink id="oalgocraft:voltaic_dagger" />, <ItemLink id="oalgocraft:voltaic_greatsword" />, <ItemLink id="oalgocraft:voltaic_halberd" /> e <ItemLink id="oalgocraft:voltaic_battle_axe" />.
- **Razioni per tecnici elettrici (`a09_farm`, facoltativa):** Porta **16x <ItemLink id="minecraft:golden_carrot" />** per sfruttare al meglio i bonus di Nourished durante gli scontri (premia con 2 <ItemLink id="powah:crystal_blazing" />).

## Armatura Completa Obbligatoria

Costruisci tutti e quattro i pezzi in sequenza (`a09_axe` -> elmo -> corazza -> gambali -> stivali):

<ItemGrid>
  <ItemIcon id="oalgocraft:voltaic_helmet" />
  <ItemIcon id="oalgocraft:voltaic_chestplate" />
  <ItemIcon id="oalgocraft:voltaic_leggings" />
  <ItemIcon id="oalgocraft:voltaic_boots" />
</ItemGrid>

- **<ItemLink id="oalgocraft:voltaic_helmet" />** (`a09_helmet`)
- **<ItemLink id="oalgocraft:voltaic_chestplate" />** (`a09_chestplate`) — premia con 6 carote d'oro
- **<ItemLink id="oalgocraft:voltaic_leggings" />** (`a09_leggings`)
- **<ItemLink id="oalgocraft:voltaic_boots" />** (`a09_boots`) — **Importante!** Ricompensa con **4x <ItemLink id="enderio:energetic_alloy_ingot" />**, che completano subito `a09_research` anche prima di aver avviato l'Alloy Smelter di Ender IO.

**Consiglio:** incanta l'armatura con Protezione IV e Caduta Morbida prima di esplorare i canyon delle Lande Voltaiche o le Catacombe dell'Undergarden.
