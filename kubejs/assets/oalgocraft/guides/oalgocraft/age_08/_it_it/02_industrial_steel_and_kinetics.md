---
navigation:
  title: Acciaio Industriale e Cinetica
  parent: index.md
  position: 20
  icon: oalgocraft:industrial_steel_ingot
item_ids:
  - oalgocraft:industrial_steel_ingot
  - create:cogwheel
  - create:water_wheel
  - create:mechanical_press
  - create:wrench
  - create:millstone
  - create:deployer
---

# 2. Acciaio Industriale e Cinetica

Costruisci passo dopo passo la tua spina dorsale meccanica. Ogni albero Create trasporta **velocità (RPM)** e **capacità di stress (SU)**: bilanciale sempre con ingranaggi e ruote idrauliche!

## Materiale Simbolo — Acciaio Industriale (`a08_signature_material`)

Forgia **4** <ItemLink id="oalgocraft:industrial_steel_ingot" /> (a X: **4×** `#c:ingots/steel`, **1×** <ItemLink id="minecraft:copper_ingot" />, **1×** <ItemLink id="minecraft:redstone" />).

<RecipeFor id="oalgocraft:industrial_steel_ingot" />

Metti da parte oltre **44 lingotti** per coprire tutto il set obbligatorio e la **Reliquia Industriale**.

## Catena Cinetica Obbligatoria

1. **Taglia ingranaggi (`a08_step_cogwheel`):** Crea **8** <ItemLink id="create:cogwheel" />. Abbina ingranaggi piccoli e <ItemLink id="create:large_cogwheel" /> per raddoppiare o dimezzare gli RPM.
   <RecipeFor id="create:cogwheel" />
2. **Sfrutta una ruota idraulica (`a08_step_water_wheel`):** Crea **1** <ItemLink id="create:water_wheel" /> e fai scorrere acqua sul bordo esterno. Concatena più ruote sullo stesso <ItemLink id="create:shaft" /> — o passa alla <ItemLink id="create:large_water_wheel" /> per molta più capacità SU!
   <RecipeFor id="create:water_wheel" />
3. **Costruisci una pressa meccanica (`a08_research`):** Crea **1** <ItemLink id="create:mechanical_press" /> e montala **2 blocchi sopra un Depot o un nastro**. Lascia cadere lingotti sotto per laminare fogli di **ferro, rame, oro e ottone**!
   <RecipeFor id="create:mechanical_press" />
4. **Forgia una chiave inglese (`a08_step_press`):** Lamina fogli d'oro e assembla **1** <ItemLink id="create:wrench" />. Tasto destro per ruotare macchinari; **Shift + Tasto destro** raccoglie subito i blocchi Create senza distruggerli!
   <RecipeFor id="create:wrench" />

*(I passi `a08_step_brass` e `a08_step_coke_brick` sono spiegati nel [Capitolo 3](03_gear_and_brass_foundry.md)!)*

## Tappe Facoltative dell'Officina

- **Macina (`a08_millstone`):** Crea una <ItemLink id="create:millstone" /> per tritare grano, ossa, coloranti e minerali grezzi.
- **Deployer (`a08_automation`):** Monta un <ItemLink id="create:deployer" /> (con mano d'ottone!) per automatizzare l'assemblaggio sequenziale dei **Meccanismi di Precisione**! Premio: **2** <ItemLink id="create:precision_mechanism" />.

<ItemGrid>
  <ItemIcon id="oalgocraft:industrial_steel_ingot" />
  <ItemIcon id="create:cogwheel" />
  <ItemIcon id="create:water_wheel" />
  <ItemIcon id="create:mechanical_press" />
  <ItemIcon id="create:wrench" />
  <ItemIcon id="create:millstone" />
  <ItemIcon id="create:deployer" />
</ItemGrid>

## Prossimo Passo

Forgia il set completo, cattura un **Bruciatore Blaze** e cola l'**Ottone** in [Equipaggiamento e Ottone](03_gear_and_brass_foundry.md).
