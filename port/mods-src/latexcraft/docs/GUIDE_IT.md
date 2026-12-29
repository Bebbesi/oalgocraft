# LatexCraft — Guida Completa per Giocatori e Amministratori

Questa guida copre tutte le meccaniche, tutti i 62 ID registrati, le ricette, le armature, i 13 modelli 3D FBX, le armi 3D, i blocchi e le trappole, il sistema di tintura selettiva e lucidatura, le icone inventario tinte dal vivo, i 9 progressi, il collare/guinzaglio opt-in e i comandi di **LatexCraft** per **Minecraft 26.4** (**NeoForge 26.4**, **Java 25**).

> **100% Standalone:** Ogni blocco, fluido, capo d'abbigliamento, arma 3D, trappola, progresso ed effetto visivo è ottenibile e pienamente funzionante in sopravvivenza senza alcuna mod opzionale. Le integrazioni con **Industrial Foregoing**, **Curios**, **FBX Skins** e **JEI** si attivano automaticamente solo quando presenti.

---

## 1. Progressione Standalone: Estrazione e Vulcanizzazione

La catena produttiva di base non richiede diamanti né Netherite e si articola in tre passaggi principali: **`latex_tap` → `latex_vat` → `vulcanizer`** (organizzati con tutti i 50 oggetti in 7 righe tematiche nella scheda Creativa `LatexCraft`).

### 1.1 Rubinetto per Lattice da Tronco (`latexcraft:latex_tap`)
- **Ricetta:** 3 `minecraft:iron_ingot` + 1 `minecraft:iron_nugget` + 2 `#minecraft:planks`.
- **Utilizzo:** Posizionalo orizzontalmente sul lato di qualsiasi tronco di legno (`#minecraft:logs`).
- **Funzionamento:**
  - Estrae periodicamente `latexcraft:liquid_latex` (predefinito: **50 mB ogni 100 tick / 5 secondi**, configurabile).
  - Se sotto al rubinetto (direttamente sotto oppure **1 blocco d'aria più in basso**) c'è una **Vasca di Raccolta Lattice (`latexcraft:latex_vat`)** o un contenitore fluidi compatibile con NeoForge `Capabilities.Fluid.BLOCK`, il lattice gocciola automaticamente al suo interno.
  - Senza una vasca sotto, il rubinetto accumula fino a **250 mB** nel proprio serbatoio interno (mostrato dagli stati 3D scolpiti `fill=0..3` e `dripping=true/false` con flangia imbullonata, rubinetto a T, coppa colma e goccia sospesa). Clicca con il tasto destro usando un'**Ampolla di Vetro** (`minecraft:glass_bottle`) per ottenere un'**Ampolla di Lattice Grezzo** (`latexcraft:raw_latex_bottle`).
  - Emette un segnale comparatore di redstone proporzionale al riempimento.

### 1.2 Vasca di Raccolta Lattice (`latexcraft:latex_vat`)
- **Ricetta:** 7 `minecraft:iron_ingot` (a forma di U).
- **Capacità:** **4.000 mB** predefiniti (configurabile da `1.000` a `64.000` mB). Accetta `latexcraft:liquid_latex` e, con Industrial Foregoing attivo, anche `industrialforegoing:latex` (`#c:latex`).
- **Interazioni (tasto destro):**
  - `minecraft:glass_bottle` → preleva **250 mB** e restituisce `latexcraft:raw_latex_bottle`.
  - `latexcraft:raw_latex_bottle` → versa **250 mB** nella vasca e restituisce `minecraft:glass_bottle`.
  - `minecraft:bucket` → preleva **1.000 mB** e restituisce `latexcraft:liquid_latex_bucket`.
  - `latexcraft:liquid_latex_bucket` (o `industrialforegoing:latex_bucket`) → versa **1.000 mB** nella vasca.
  - Supporta tubi/cisterne di altre mod tramite `Capabilities.Fluid.BLOCK`, 4 livelli 3D di riempimento (`latex_vat_fill1..4`) e segnali comparatore.

### 1.3 Lattice Liquido (`latexcraft:liquid_latex`)
- Fluido viscoso bianco-crema (`latexcraft:liquid_latex` / `latexcraft:liquid_latex_flowing`) posizionabile con `latexcraft:liquid_latex_bucket` (`latexcraft:liquid_latex_block`). Rallenta il movimento con leggera spinta di galleggiamento.
- **Scorciatoie da banco/fornace (senza Vulcanizzatore):**
  - Cuocere `raw_latex_bottle` in fornace → `latexcraft:latex_sheet`.
  - `liquid_latex_bucket` (crafting shapeless) → `4× latexcraft:latex_sheet`.
  - Cuocere `latex_sheet` in fornace → `latexcraft:vulcanized_rubber` (oppure `latex_sheet` + combustibile/catalizzatore al banco per `2× vulcanized_rubber`).

### 1.4 Vulcanizzatore di Lattice (`latexcraft:vulcanizer`)
- **Ricetta:** 4 `minecraft:iron_ingot` + 1 `minecraft:bucket` + 2 `minecraft:redstone` + 1 `minecraft:furnace` + 1 `minecraft:copper_ingot`.
- **Alimentazione:** Funziona con qualsiasi **combustibile da fornace** oppure con energia **FE opzionale** (buffer interno **20.000 FE**, consumo predefinito **20 FE/tick** tramite `Capabilities.Energy.BLOCK`).
- **Serbatoio interno:** **4.000 mB** (riempibile tramite tubi fluidi, tasto destro diretto con `raw_latex_bottle` / `liquid_latex_bucket` / `industrialforegoing:latex_bucket`, oppure inserendo contenitori nello slot di ingresso primario).
- **GUI Texturizzata HQ e Vapore di Vulcanizzazione:**
  - Utilizza la texture `256×256` `assets/latexcraft/textures/gui/vulcanizer.png` con telaio industriale bisellato (`176×166`), indicatore fluido animato con ondeggiamento cremoso e menisco lucido, barra energia FE ciano pulsante, fiamma dinamica, freccia di vulcanizzazione rosa-magenta con bagliore scorrevole e tooltip dettagliati su `mB / 4000 mB`, `FE / 20000 FE`, avanzamento `%` + secondi rimanenti e combustione / alimentazione FE.
  - Quando attivo (`LIT=true`), emette sbuffi di vapore di vulcanizzazione (`SMOKE` e `CAMPFIRE_COSY_SMOKE` dallo sfiatatoio superiore o dalla bocca anteriore), occasionali scintille calde dalle resistenze (`SMALL_FLAME`) e discreti crepitii/sibili di autoclave.
- **Principali ricette del Vulcanizzatore (`latexcraft:vulcanizing`):**

| Ingresso Primario | Catalizzatore | Fluido (`#c:latex`) | Risultato | Tempo | XP |
|---|---|---:|---|---:|---:|
| `latexcraft:raw_latex_bottle` | — | — | `2× latexcraft:latex_sheet` | 120 tick (6s) | 0.35 |
| — | — | 250 mB | `2× latexcraft:latex_sheet` | 140 tick (7s) | 0.35 |
| `latexcraft:latex_sheet` | `minecraft:coal` o `minecraft:charcoal` | — | `2× latexcraft:vulcanized_rubber` | 160 tick (8s) | 0.50 |
| — | `minecraft:coal` | 500 mB | `3× latexcraft:vulcanized_rubber` | 180 tick (9s) | 0.55 |
| — | `minecraft:slime_ball` | 250 mB | `6× latexcraft:latex_goo_ball` | 100 tick (5s) | 0.30 |
| `latexcraft:vulcanized_rubber` | `minecraft:iron_ingot` | — | `1× latexcraft:rubber_steel_ingot` | 220 tick (11s) | 0.65 |
| `latexcraft:vulcanized_rubber` | `minecraft:iron_ingot` | 250 mB | `2× latexcraft:rubber_steel_ingot` | 240 tick (12s) | 0.75 |

### 1.5 Ingredienti Base (9 ID)
- `latexcraft:raw_latex_bottle` — Ampolla di Lattice Grezzo (250 mB).
- `latexcraft:latex_sheet` — Foglio di Lattice Lucido (base per capi flessibili, pannelli, blocchi decorativi).
- `latexcraft:vulcanized_rubber` — Gomma Vulcanizzata (base per gomma elastica, suole e lega acciaio-gomma).
- `latexcraft:rubber_steel_ingot` / `latexcraft:rubber_steel_nugget` — Lingotto e Pepita di Acciaio-Gomma (materiale tra Diamante e Netherite).
- `latexcraft:latex_goo_ball` — Sfera di Gel di Lattice (munizione per `goo_sprayer` e componente di trappole).
- `latexcraft:filter_cartridge` — Cartuccia Filtro Respiratore (ricarica `gas_mask` e `tactical_gas_mask`).
- `latexcraft:steel_ring` — Anello a D in Acciaio Lucido (componente per imbracatura, collari, guinzaglio e palo).
- `latexcraft:latex_strap` — Cinghia in Lattice Lucido (componente per imbracatura, frusta, collari e stivali).

---

## 2. Integrazione Opzionale con Industrial Foregoing

Quando `industrialforegoing` è installato e `enableIfCompat = true` in `config/latexcraft-local.toml`:
- **Tag fluido condiviso `#c:latex`:** `industrialforegoing:latex` è accettato nativamente dalla **Vasca di Raccolta Lattice** (`latex_vat`) e dal **Vulcanizzatore** (`vulcanizer`), sia via tubi sia tramite `industrialforegoing:latex_bucket`.
- **7 Ricette condizionali (`neoforge:mod_loaded` `"industrialforegoing"`):**
  - *Banco di lavoro:*
    - `industrialforegoing:latex_bucket` → `latexcraft:liquid_latex_bucket`
    - `industrialforegoing:latex_bucket` + `4× minecraft:glass_bottle` → `4× latexcraft:raw_latex_bottle`
    - `industrialforegoing:dryrubber` → `1× latexcraft:vulcanized_rubber`
    - `industrialforegoing:dryrubber` + `minecraft:slime_ball` → `2× latexcraft:latex_goo_ball`
    - `industrialforegoing:plastic` → `2× latexcraft:latex_sheet`
  - *Vulcanizzatore (`latexcraft:vulcanizing`):*
    - `industrialforegoing:dryrubber` → `2× latexcraft:vulcanized_rubber` (140 tick, 0.45 XP)
    - `industrialforegoing:plastic` → `3× latexcraft:latex_sheet` (120 tick, 0.40 XP)
- **Tag oggetti comuni:** `c:latex`, `c:rubber`, `c:plastics`, `c:ingots/rubber_steel`, `c:nuggets/rubber_steel`, `c:storage_blocks/rubber_steel`.

---

## 3. Armature, Capi Indossabili, 13/13 Modelli 3D FBX e Slot Curios

LatexCraft introduce due materiali d'armatura:
- **`LATEX`:** Durabilità base `18`, Difesa totale `13` (2/5/4/2), Robustezza `0.5`/pezzo, Incantabilità `22`, riparabile con `#latexcraft:repairs_latex_armor` (`latex_sheet`, `vulcanized_rubber`).
- **`RUBBER_STEEL`:** Durabilità base `35` (tra Diamante `33` e Netherite `37`), Difesa totale `20` (3/8/6/3), Robustezza `2.5`/pezzo (`10.0` totale), Resistenza al contraccolpo `0.08`/pezzo (`0.32` totale), Incantabilità `16`, riparabile con `#latexcraft:repairs_rubber_steel_armor` (`rubber_steel_ingot`).

### 3.1 Catalogo Capi e Slot (Vanilla + Curios + 13/13 FBX 3D)

Con **Curios API** installato (`enableCuriosCompat = true`), `data/latexcraft/curios/entities/player.json` abilita i 5 slot `head`, `necklace`, `body`, `hands` e `feet`. Gli oggetti equipaggiati negli slot Curios mantengono tutte le loro abilità speciali e il rendering 3D senza sommare difesa grezza d'armatura sopra un set armatura completo. Con **FBX Skins** (`fbxskins`) attivo, **il 100% dei 14 capi indossabili** viene renderizzato tramite **13 modelli `.fbx` scolpiti sul rig Callie** (e `LatexArmorLayer` fornisce fallback vanilla distinti per tutti i 13 slot quando `fbxskins` è assente).

| Item ID | Nome IT | Slot Vanilla | Slot Curios | Slot 3D FBX | Bonus & Meccaniche |
|---|---|---|---|---|---|
| `latexcraft:gas_mask` | Maschera Antigas in Lattice | Testa (`HEAD`) | `head` | `GAS_MASK` | Blocca e rimuove **Veleno, Wither, Nausea, Cecità, Oscurità** (`-20` carica per pulizia) e fornisce **Respirazione Acquatica** sott'acqua (`-1`/tick). Carica filtro base: **6.000 tick** (5 min). Respiro periodico (`gas_mask_breath`). |
| `latexcraft:tactical_gas_mask` | Maschera Antigas Tattica in Lattice | Testa (`HEAD`) | `head` | `TACTICAL_GAS_MASK` | Come `gas_mask`, ma armatura Rubber-Steel (`3` dif, `2.5` rob, `0.08` KB), **doppia capacità filtro** (**12.000 tick**) e **Visione Notturna** attivabile/disattivabile con **Accovacciato + Tasto Destro** (`-1` carica ogni 4 tick). Attivando la NV si accendono le **ottiche ciano emissive a piena luminosità** sia sul modello 3D FBX (`TactMask_Emissive`) sia sul fallback vanilla `LatexArmorLayer`! |
| `latexcraft:latex_catsuit_chest` | Corpetto Catsuit in Lattice Lucido | Torace (`CHEST`) | `body` | `CATSUIT` | `-35%` danni da fulmine per pezzo (`-70%` in coppia). Indossando corpetto + leggings: **+10% velocità di movimento** e **+0.04 forza di salto**, con discreto scricchiolio in corsa (`latex_squeak`). |
| `latexcraft:latex_catsuit_leggings` | Leggings Catsuit in Lattice Lucido | Gambe (`LEGS`) | — | `CATSUIT` | Si abbina al corpetto Catsuit per attivare il bonus agilità e l'isolamento elettrico (supporta tinte e finiture lucide indipendenti tra parte superiore e inferiore su `latex_catsuit.fbx`). |
| `latexcraft:latex_harness` | Imbracatura in Lattice Lucido | Torace (`CHEST`) | `body` | `HARNESS` | Su Torace: `4` dif, `2.0` rob, `0.15` KB (su Curios `body`: `+1.0` rob, `+0.08` KB). **Sinergia Collare:** indossata con un collare aggiunge `+1.0` robustezza e `+0.15` resistenza al contraccolpo. |
| `latexcraft:latex_gloves` | Guanti Lunghi in Lattice | Mano secondaria (`OFFHAND`) | `hands` | `GLOVES` | **+15% Velocità d'Attacco** e **+20% Velocità di Scavo** (gli ID dei modificatori sono condivisi per evitare doppio stacking tra mano secondaria e Curios). |
| `latexcraft:latex_boots` | Stivali Alti in Lattice | Piedi (`FEET`) | `feet` | `BOOTS` | **Immunità totale alle trappole di gel**, **~-50% danni da caduta totali** (combinati con la sinergia *Boots Shock-Absorb* e tonfo sordo da cadute `>= 3` blocchi), **+0.45 mobilità in acqua** e scivolata controllata in sprint acquatico. |
| `latexcraft:latex_heels` | Tacchi a Spillo in Lattice | Piedi (`FEET`) | `feet` | `HEELS` | **Immunità totale alle trappole di gel**, `-15%` danni da caduta, **+0.08 forza di salto**, contraccolpo di calpestio sui colpi critici, **+15% danni critici perforanti in caduta** (*Heels Precision Crit*), ticchettio ritmico (`heel_click`) e **scintille metalliche dei tacchi** in corsa/atterraggio su pietra e metallo (`LatexClientFxEvents`). |
| `latexcraft:latex_collar` | Collare in Lattice con Anello a D | Testa (`HEAD`) / `OFFHAND` | `necklace` | `COLLAR` | Durabilità `256`, raggio elastico guinzaglio **6,0 blocchi**, attiva sinergia Imbracatura, ancoraggio 3D calibrato sull'anello a D frontale. |
| `latexcraft:reinforced_collar` | Collare Rinforzato in Acciaio-Gomma | Testa (`HEAD`) / `OFFHAND` | `necklace` | `REINFORCED_COLLAR` | Durabilità `1.024` (anti-rottura allo strappo), raggio elastico **8,0 blocchi**, attiva sinergia Imbracatura, modello 3D corazzato dedicato con ancoraggio calibrato sul grillo a D anteriore. |
| `latexcraft:rubber_steel_helmet`, `latexcraft:rubber_steel_chestplate`, `latexcraft:rubber_steel_leggings`, `latexcraft:rubber_steel_boots` | Set Completo in Acciaio-Gomma | `HEAD` / `CHEST` / `LEGS` / `FEET` | — | `RUBBER_STEEL_*` (4 slot) | Difesa `3/8/6/3`, `-20%` danni elettrici per pezzo, **rimbalzo elastico in mischia** sugli attaccanti con `2+` pezzi (cooldown 15 tick). `rubber_steel_boots` conferisce **immunità alle trappole di gel**. Set completo di 4 modelli 3D FBX da esoscheletro (elmo con ritagli sagomati per le orecchie da volpe, piastre rigide in acciaio spazzolato e suole scolpite). |

### 3.2 Ricarica dei Filtri della Maschera Antigas
Puoi ricaricare `gas_mask` o `tactical_gas_mask` con `latexcraft:filter_cartridge` in **tre modi**:
1. **Banco di lavoro:** Maschera + `filter_cartridge` (`latexcraft:gas_mask_recharge`).
2. **Direttamente in inventario:** Prendi una `filter_cartridge` sul cursore e fai **clic destro** sopra la maschera.
3. **Incudine:** Maschera + `filter_cartridge` (costo `1` livello XP).

---

## 4. Tintura Selettiva Salva-Hardware, Icone Tinte dal Vivo, Lucidatura a 4 Livelli e Lavaggio

Tutti gli **11 oggetti in lattice tingibili** (`gas_mask`, `tactical_gas_mask`, `latex_catsuit_chest`, `latex_catsuit_leggings`, `latex_harness`, `latex_gloves`, `latex_boots`, `latex_heels`, `latex_collar`, `reinforced_collar`, `latex_leash`) supportano tintura personalizzata, finitura lucida e lavaggio:

### 4.1 Tintura Selettiva Salva-Hardware (`latexcraft:special_latex_dye`)
- Combina al banco di lavoro un oggetto tingibile con **uno o più dei 16 coloranti Minecraft** (o `#c:dyes/*`).
- Più coloranti si miscelano con preservazione della luminosità (stile armature in pelle), salvando sia `latexcraft:latex_color` (ARGB) sia `minecraft:dyed_color` (RGB) per piena compatibilità tra 3D FBX, icone inventario, overlay vanilla e guinzagli.
- **Preservazione Hardware:** la tintura colora **SOLO** le superfici in lattice/gomma — fibbie cromate, piastre in acciaio, cerniere, anelli a D, visiere fumé, ottiche ciano NV, suole carrarmato e suole cremisi dei tacchi a spillo restano **sempre non tinte (`0xFFFFFFFF`)** sia sui modelli 3D FBX (`FbxMaterialPolisher`) sia nelle icone!
- **Icone Inventario Tinte dal Vivo (`LatexItemTints`):** tutti i **10** capi indossabili tingibili (`gas_mask`, `tactical_gas_mask`, `latex_catsuit_chest`, `latex_catsuit_leggings`, `latex_harness`, `latex_gloves`, `latex_boots`, `latex_heels`, `latex_collar`, `reinforced_collar`) utilizzano l'`ItemTintSource` MC 26.4 personalizzato **`latexcraft:latex_color`** (`models/item/<nome>_tinted.json`), tingendo dal vivo `layer0` (`textures/item/<nome>_tint_base.png`) in inventario, hotbar, GUI e oggetti a terra mentre `layer1` (`textures/item/<nome>_hardware_overlay.png`) mantiene cromature, lenti, LED NV e suole nitidi e intatti. (`latex_leash` usa il modello 3D impugnato e applica la tinta alla corda elastica resa nel mondo.)
- Conserva intatti lucentezza, carica del filtro, incantesimi e durabilità.

### 4.2 Lucidatura a 4 Livelli (`latexcraft:special_latex_polish`)
- Combina al banco di lavoro un oggetto tingibile con **1–3 agenti lucidanti**: `minecraft:honeycomb` (Favo) o `latexcraft:raw_latex_bottle` (restituisce `minecraft:glass_bottle` vuota).
- Ogni agente fa avanzare il componente `latexcraft:latex_gloss` di un livello nel ciclo:

| Livello | Nome IT / EN | Valore Gloss | Effetto Visivo |
|---|---|---:|---|
| 0 | **Opaco** (`Matte`) | `0.25` (`25%`) | Gomma vulcanizzata satinata a basso riflesso |
| 1 | **Lucido** (`Glossy`) | `0.60` (`60%`) | Riflesso morbido classico |
| 2 | **Alta Lucentezza** (`High-Gloss`) | `0.85` (`85%`) *(predefinito nuovo: `0.92`)* | Lattice lucido standard da studio |
| 3 | **Effetto Specchio Bagnato** (`Mirror Wet`) | `1.00` (`100%`) | Massima brillantezza speculare + delicati **luccichii speculari in movimento** (`LATEX_GLOSS >= 0.98`, sblocca il progresso `latexcraft:mirror_finish`) |

> Con un oggetto nuovo (`0.92`, che ricade in *Alta Lucentezza*), aggiungere 1 agente porta subito a **Effetto Specchio Bagnato (`1.00`)**; 2 agenti passano a **Opaco (`0.25`)**; 3 agenti a **Lucido (`0.60`)**.

### 4.3 Lavaggio nel Calderone d'Acqua
- Fai **tasto destro** con un oggetto tinto o lucidato su un **Calderone d'Acqua** (`minecraft:water_cauldron` con livello `>= 1`).
- Ripristina colore e lucentezza ai valori predefiniti (**Nero Corvino `#14161A`** e gloss **`92%`**), rimuove `minecraft:dyed_color`, scala di `1` il livello dell'acqua e conserva incantesimi, durabilità e carica filtro.

### 4.4 Tooltip Arricchiti
Ogni capo mostra nel tooltip: nome colore + codice esadecimale `#RRGGBB`, livello di finitura, badge `[Curios: <Slot>]`, badge `[Avatar 3D FBX]` e avanzamento live della sinergia **Isolamento Gomma (`X/3+`)**. Con i tooltip avanzati (`F3+H`) mostra anche il promemoria rapido per tintura/lucidatura/calderone.

---

## 5. Armi, Modelli 3D Impugnati e Sinergie di Combattimento

### 5.1 Arsenale (`RubberSteelMaterial`: durabilità `1850`, incantabilità `18`, riparabile con `rubber_steel_ingot`)

Tutte le 5 armi più `latexcraft:latex_leash` usano definizioni MC 26.4 `minecraft:display_context` (`assets/latexcraft/items/<nome>.json`): mostrano le icone 2D nitide (`latexcraft:item/<nome>`) in `gui`, `fixed`, `head` e `on_shelf`, e **modelli 3D scolpiti multi-elemento** (`assets/latexcraft/models/item/<nome>_3d.json`, texturizzati da `textures/item/weapon_3d_atlas.png`) in prima persona, terza persona e a terra (con accenti ciano emissivi e serbatoio di gel traslucido in vetro satinato su `goo_sprayer_3d`).

| Arma (Item ID) | Danno Base | Velocità | DPS Base | Speciale & Cooldown |
|---|---:|---:|---:|---|
| **Manganello Elettrico** (`latexcraft:rubber_steel_baton`) | `5.5` | `2.1/s` | `11.55` | `+0.6` contraccolpo. **Tasto destro:** onda d'urto elettrica raggio `4.5` blocchi (`4.0` danni, contraccolpo radiale, Lentezza II + Debolezza I per `60` tick, `baton_shock`, cooldown `100` tick / `5s`). |
| **Maglio Rimbalzante** (`latexcraft:rubber_steel_maul`) | `10.0` | `0.9/s` | `9.00` | `+1.5` contraccolpo, disabilita scudi per `5s`. **Schianto in caduta** (`>= 1.5` blocchi, cooldown `60` tick / `3s`) o **Tasto destro** (cooldown `140` tick / `7s`): onda elastica raggio `5.0` blocchi (`6–16` danni + lancio verso l'alto dei nemici, `rubber_bounce`, **zero danni da caduta per chi lo impugna**). |
| **Frusta in Lattice** (`latexcraft:latex_whip`) | `5.0` | `1.8/s` | `9.00` | Durabilità `1400`, **portata estesa `5.5` blocchi** (`+2.5`). **Tasto destro:** schiocco (`whip_crack`, portata `6.5` blocchi, `4.0` danni, cooldown `22`/`14` tick) che **attira i bersagli leggeri** verso il giocatore. **+50% danni bonus** contro bersagli bloccati nel gel! |
| **Katana in Acciaio-Gomma** (`latexcraft:rubber_steel_blade`) | `7.5` | `1.7/s` | `12.75` | `+0.35` sweep. **Tasto destro (tieni premuto):** parata elastica fino a `40` tick che riduce i danni in arrivo del **60%** (`35` tick CD) o dell'**80% con Parata Perfetta** nei primi `10` tick (`25` tick CD, `+3.0` contrattacco e rimbalzo violento sull'attaccante, `rubber_bounce`). |
| **Spruzzatore Pressurizzato di Gel** (`latexcraft:goo_sprayer`) | `2.5` (diretto) | — (`18` tick CD) | — | Durabilità `640`. Consuma `latexcraft:latex_goo_ball` (gratis in Creativa) per sparare `latexcraft:latex_goo_projectile`: applica Lentezza III + Oozing (`120` tick) su colpo diretto e crea pozzanghere temporanee di `latex_goo_trap` all'impatto (`goo_squelch`). |

### 5.2 Sinergie di Combattimento (`com.latexcraft.combat`)
1. **Sinergia Frusta + Gel (*Whip + Goo Synergy*):** Colpire con `latex_whip` un bersaglio rallentato dal gel (dentro `latex_goo_trap` / `solid_goo_block` senza calzature immuni, colpito da `goo_sprayer` con `Slowness + Oozing`, o affetto da `Slowness II+` + `Mining Fatigue`) infligge un **+25% bonus critico di schiocco** aggiuntivo sopra al +50% della frusta, con `whip_crack` acuto e particelle di gel + critico.
2. **Bonus Set Isolamento Gomma (*Rubber Insulation*):** Indossare **`>= 3` categorie distinte** tra i 14 capi isolanti in lattice/acciaio-gomma (testa, torace, imbracatura, gambe, piedi, mani, collare — tra armatura, Curios e mano secondaria) conferisce **-40% danni da fulmini/scariche elettriche** (pavimento minimo di sicurezza `10%` del danno originale) e **-40% danni dai tick di Veleno**.
3. **Assorbimento Urti Stivali (*Boots Shock-Absorb*):** `latex_boots` riduce ulteriormente il danno da caduta del `-35%` (composto con `WearableEvents` per un totale netto di **-50%**) con tonfo elastico su cadute `>= 3` blocchi.
4. **Critico di Precisione Tacchi (*Heels Precision Crit*):** I colpi critici in caduta con `latex_heels` infliggono **+15% danni perforanti** (`1.15×`), accompagnati da scintille critiche, contraccolpo di calpestio e `heel_click`.

---

## 6. Blocchi Decorativi, Funzionali e Trappole

Tutti i 12 blocchi funzionali/macchinari non-cubici (`latex_tap`, `latex_tap_filled`, `latex_tap_dripping`, `latex_vat`, `latex_vat_fill1..4`, `tether_post`, `pressure_goo_mine`, `pressure_goo_mine_triggered`, `latex_goo_trap`) dispongono di modelli architettonici 3D multi-elemento scolpiti e mappati sulle texture HQ di LatexCraft.

### 6.1 Blocchi Architettonici Lucidi (9 ID)
Con passo gommoso e sottile accento sonoro `latex_squeak`:
- `latexcraft:black_latex_block`, `crimson_latex_block`, `pink_latex_block`, `cyan_latex_block`, `white_latex_block`, `smoked_latex_block`
- `latexcraft:latex_panel` (Pannello Murale), `latexcraft:latex_tiles` (Piastrelle), `latexcraft:hazard_rubber_block` (Strisce di Pericolo)

### 6.2 Blocchi Funzionali, Rinforzati e Trappole (8 ID)
- **`latexcraft:padded_latex_block`:** Assorbe **-80% danni da caduta** (`0.20×`), smorza movimento e salto (`0.85×`).
- **`latexcraft:rubber_block`:** **Zero danni da caduta** e rimbalzo super-elastico verso l'alto (`restitution = 1.05`, `rubber_bounce`). **Accovacciati** per annullare il rimbalzo.
- **`latexcraft:rubber_steel_block`:** Blocco rinforzato ad alta resistenza alle esplosioni (`30.0`, durezza `6.0`, `-25%` danni da caduta).
- **`latexcraft:rubber_steel_grate`:** Grata trasparente cutout e **allagabile (`waterlogged`)** con resistenza esplosioni `24.0` e durezza `5.0`.
- **`latexcraft:latex_goo_trap`:** Sottile pozzanghera organica a 3 livelli: applica **Lentezza IV** + **Affaticamento da Scavo I** (`40` tick) e frena drasticamente la velocità (`0.25×` orizzontale, `0.55×` verticale). **Completamente ignorata** da chi indossa `latex_boots`, `latex_heels` o `rubber_steel_boots`! Le pozzanghere spruzzate o da mina hanno `temporary=true` e svaniscono dopo `400` tick (20s, configurabile). **Loot Table Anti-Dupe (`data/latexcraft/loot_table/blocks/latex_goo_trap.json`):** solo le trappole permanenti piazzate dal giocatore (`temporary=false`) rilasciano `latexcraft:latex_goo_trap`; le pozzanghere temporanee (`temporary=true`) non rilasciano nulla se distrutte.
- **`latexcraft:pressure_goo_mine`:** Mina a pressione che si innesca al passaggio di entità viventi **non accovacciate**: genera una chiazza **3×3** di `latex_goo_trap` temporaneo + piccolo lancio elastico verso l'alto (`goo_squelch`).
- **`latexcraft:solid_goo_block`:** Cubo viscoso tipo sabbie mobili (riduce i danni da caduta del `-90%`, senza soffocamento). Chi indossa calzature immuni al gel ci cammina sopra normalmente; gli altri possono saltare ripetutamente per risalire.
- **`latexcraft:tether_post`:** Palo d'ancoraggio allagabile con anello a D 3D cavo cromato in cima (`y = 0.90625`, punto d'attacco per il Guinzaglio Elastico).

---

## 7. Progressi in Sopravvivenza (9 Traguardi)

Tutti i 9 progressi sotto `data/latexcraft/advancement/` formano un albero aciclico completamente raggiungibile in modalità standalone a partire da `latexcraft:root`:

| ID Progresso | Titolo IT | Genitore | Cornice | Icona | Condizione di Sblocco |
|---|---|---|---|---|---|
| `latexcraft:root` | **LatexCraft** | *(radice)* | `task` | `latex_tap` | Crea `latex_tap` o ottieni `raw_latex_bottle` |
| `latexcraft:tapping` | **Linfa e Lucentezza** | `root` | `task` | `raw_latex_bottle` | Ottieni `raw_latex_bottle` o `liquid_latex_bucket` |
| `latexcraft:vulcanizing` | **Calore e Cura** | `tapping` | `task` | `vulcanizer` | Ottieni `vulcanized_rubber` |
| `latexcraft:rubber_steel` | **Lega Composita** | `vulcanizing` | `goal` | `rubber_steel_ingot` | Forgia `rubber_steel_ingot` |
| `latexcraft:full_latex_set` | **Lucentezza Totale** | `vulcanizing` | `challenge` | `gas_mask` | Raccogli `gas_mask` o `tactical_gas_mask`, `latex_catsuit_chest`, `latex_catsuit_leggings` e `latex_boots` o `latex_heels` |
| `latexcraft:tactical_ops` | **Operazioni Tattiche** | `vulcanizing` | `goal` | `tactical_gas_mask` | Crea `tactical_gas_mask` |
| `latexcraft:armored_rubber_steel` | **Corazzato Composito** | `rubber_steel` | `challenge` | `rubber_steel_chestplate` | Forgia tutti e 4 i pezzi `rubber_steel_{helmet,chestplate,leggings,boots}` |
| `latexcraft:mirror_finish` | **Finitura a Specchio** | `vulcanizing` | `goal` | `latex_heels` | Lucida uno qualsiasi degli 11 oggetti tingibili fino a **Effetto Specchio Bagnato** (`latexcraft:latex_gloss = 1.0`) |
| `latexcraft:collar_and_leash` | **Al Guinzaglio** | `vulcanizing` | `task` | `latex_leash` | Ottieni `latex_collar` o `reinforced_collar` insieme a `latex_leash` |

---

## 8. Sistema Collare e Guinzaglio Opt-In (Sicurezza e Privacy)

Il sistema di collare e guinzaglio è progettato per il multiplayer con **consenso esplicito lato server** e **fuga immediata sempre garantita**.

### 8.1 Come Funziona
1. **Mob:** Puoi usare `latexcraft:latex_leash` direttamente con il tasto destro su qualsiasi creatura vivente (esclusi gli Armor Stand) per agganciarla o sganciarla (`leash_attach`).
2. **Giocatori (Consenso Obbligatorio):**
   - Il giocatore bersaglio deve indossare `latexcraft:latex_collar` (raggio elastico `6.0` blocchi) o `latexcraft:reinforced_collar` (raggio `8.0` blocchi) nello slot Curios `necklace`, nello slot elmo o nella mano secondaria.
   - Inoltre, deve aver dato consenso esplicito tramite `/latexcraft leash allow` oppure `/latexcraft leash trust <giocatore>`. Per impostazione predefinita, il consenso è **DISATTIVO** per tutti.
3. **Ancoraggio:** Mentre tieni uno o più bersagli al guinzaglio, fai tasto destro su un **`latexcraft:tether_post`** o su una qualsiasi staccionata (`#minecraft:fences`) per legarli al palo (tasto destro di nuovo per sganciarli).
4. **Rilascio rapido da chi tiene il guinzaglio:** **Accovacciato + Tasto Destro** in aria con il guinzaglio rilascia tutti i bersagli tenuti.
5. **Fuga Immediata Garantita (Anti-Griefing):** Un giocatore legato può liberarsi **istantaneamente in qualsiasi momento** premendo **`Maiusc + K`** (tasto configurabile `key.latexcraft.leash_release`) oppure eseguendo **`/latexcraft leash release`**.
6. **Protezioni Automatiche:** La fisica segue una molla elastica smorzata (legge di Hooke). Il guinzaglio si sgancia e si pulisce automaticamente se la distanza supera **`24` blocchi** (configurabile), al cambio di dimensione, alla morte o al logout.

### 8.2 Comandi Privacy del Guinzaglio (Nessun permesso OP richiesto)

| Comando | Effetto |
|---|---|
| `/latexcraft leash allow` | Attiva il consenso opt-in per tutti i giocatori (quando indossi un collare). |
| `/latexcraft leash deny` | Disattiva il consenso, svuota la lista fidati e rilascia immediatamente eventuali guinzagli attivi. |
| `/latexcraft leash trust <player>` | Autorizza un giocatore specifico ad agganciare il tuo collare. |
| `/latexcraft leash untrust <player>` | Rimuove un giocatore dalla lista fidati (sganciandoti subito se ti stava tenendo). |
| `/latexcraft leash release` | Ti libera immediatamente se sei legato, oppure rilascia tutti i bersagli che stai tenendo. |
| `/latexcraft leash status` | Mostra stato consenso globale, giocatori fidati, collare attivo e stato del guinzaglio. |

---

## 9. Comandi Client `/latexcraft fbx` (Calibrazione 13 Slot dal Vivo)

Quando **FBX Skins** (`fbxskins`) è installato, tutti i **13 capi indossabili** vengono renderizzati come modelli 3D adattati automaticamente al tuo avatar. Puoi calibrarli dal vivo senza riavviare il gioco (le modifiche vengono salvate subito in `config/latexcraft-fbx-client.toml`):

| Comando Client | Descrizione |
|---|---|
| `/latexcraft fbx` o `/latexcraft fbx info` | Mostra stato globale, rilevamento Iris/shader, statistiche asset `N/13` caricati e offset/scala di tutti i 13 pezzi. |
| `/latexcraft fbx reload` | Ricarica `latexcraft-fbx-client.toml` e invalida/rigenera le cache dei modelli 3D FBX. |
| `/latexcraft fbx offset <piece> <x> <y> <z>` | Imposta l'offset fine in metri (`-0.5` .. `+0.5`) per il pezzo o gruppo (`boots_heels`, `rubber_steel`) indicato. |
| `/latexcraft fbx scale <piece> <s>` | Imposta il moltiplicatore di scala uniforme (`0.75` .. `1.25`) per il pezzo o gruppo (`boots_heels`, `rubber_steel`) indicato. |
| `/latexcraft fbx toggle <target>` | Attiva/disattiva la visibilità di un pezzo, dei gruppi `boots_heels` o `rubber_steel`, di `all` (tutti i capi FBX), di `first_person_head` (nasconde tutti e 3 i capi testa in prima persona) o di `iris_shadow` (guardia shadow pass Iris/Oculus). |
| `/latexcraft fbx gloss <boost>` | Regola il moltiplicatore di lucentezza speculare (`0.0` .. `2.0`, predefinito `1.0`). |
| `/latexcraft fbx reset [piece]` | Ripristina un singolo pezzo/gruppo (o tutti i parametri FBX se omesso) ai valori predefiniti. |

- **Tutti i 13 nomi `<piece>` validi:** `gas_mask`, `tactical_gas_mask`, `catsuit`, `harness`, `gloves`, `boots`, `heels`, `collar`, `reinforced_collar`, `rubber_steel_helmet`, `rubber_steel_chestplate`, `rubber_steel_leggings`, `rubber_steel_boots` — più i gruppi rapidi **`boots_heels`** (`footwear`) e **`rubber_steel`** (`rs`).

---

## 10. Riferimento Chiavi di Configurazione (Admin & Client)

### `config/latexcraft-local.toml` (`ModConfig.COMMON_SPEC`)

| Sezione | Chiave | Predefinito | Intervallo | Descrizione |
|---|---|---:|---|---|
| `[fluids]` | `tapDripIntervalTicks` | `100` | `10..2400` | Tick tra una goccia e l'altra del `latex_tap`. |
| `[fluids]` | `tapDripAmountMb` | `50` | `1..1000` | mB di lattice liquido prodotti per goccia. |
| `[fluids]` | `vatCapacityMb` | `4000` | `1000..64000` | Capacità massima in mB del `latex_vat`. |
| `[vulcanizer]` | `vulcanizerBaseTicks` | `200` | `20..2400` | Durata base in tick delle ricette del Vulcanizzatore. |
| `[vulcanizer]` | `vulcanizerFePerTick` | `20` | `0..1000` | FE/tick consumati quando alimentato a energia FE. |
| `[wearables]` | `gasMaskFilterDurationTicks` | `6000` | `200..72000` | Tick di protezione per una carica filtro completa. |
| `[leash]` | `leashDefaultLength` | `6.0` | `2.0..16.0` | Lunghezza elastica (blocchi) del `latex_collar`. |
| `[leash]` | `leashReinforcedLength` | `8.0` | `2.0..20.0` | Lunghezza elastica (blocchi) del `reinforced_collar`. |
| `[leash]` | `leashSnapDistance` | `24.0` | `8.0..64.0` | Distanza di rottura di sicurezza del guinzaglio. |
| `[traps]` | `gooTemporaryDecayTicks` | `400` | `40..6000` | Durata in tick delle pozzanghere temporanee di gel. |
| `[compat]` | `enableIfCompat` | `true` | `true/false` | Abilita interoperabilità con Industrial Foregoing. |
| `[compat]` | `enableCuriosCompat` | `true` | `true/false` | Abilita integrazione slot Curios API. |

### `config/latexcraft-client.toml` (`ModConfig.CLIENT_SPEC`)

| Sezione | Chiave | Predefinito | Intervallo | Descrizione |
|---|---|---:|---|---|
| `[rendering]` | `enableFbxWearables` | `true` | `true/false` | Abilita il layer 3D FBX sugli avatar `fbxskins`. |
| `[rendering]` | `enableGasMaskHudOverlay` | `true` | `true/false` | Mostra la cornice visiera semitrasparente in prima persona. |
| `[rendering]` | `enableLatexAmbientSounds` | `true` | `true/false` | Abilita effetti sonori ambientali e scintille metalliche dei tacchi. |
| `[rendering]` | `fbxBoneCacheTimeoutMs` | `500` | `100..5000` | Scadenza cache (ms) per gli ancoraggi 3D collare/mani. |

### `config/latexcraft-fbx-client.toml` (`LatexClientConfig.SPEC`)
Contiene le sezioni `[general]` (`enableFbxWearables`, `glossSpecularBoost`, `firstPersonHideHeadWearables`, `irisSafeShadowPass`), `[visibility]` (tutti i 14 toggle: `showGasMask`, `showTacticalGasMask`, `showCatsuit`, `showHarness`, `showGloves`, `showBootsHeels`, `showBoots`, `showHeels`, `showCollar`, `showReinforcedCollar`, `showRubberSteelHelmet`, `showRubberSteelChestplate`, `showRubberSteelLeggings`, `showRubberSteelBoots`) e `[pieces.<piece>]` (`offsetX`, `offsetY`, `offsetZ`, `scale`) per tutti i 13 pezzi. Per i dettagli tecnici completi consulta [FBXCRAFT_INTEGRATION.md](FBXCRAFT_INTEGRATION.md).
