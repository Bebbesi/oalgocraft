---
navigation:
  title: Industrial Steel & Kinetics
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

# 2. Industrial Steel & Kinetics

Build your core mechanical line step by step. Every Create shaft carries **rotational speed (RPM)** and **Stress capacity (SU)** — keep them balanced with cogwheels and water wheels!

## Signature Material — Industrial Steel (`a08_signature_material`)

Craft **4** <ItemLink id="oalgocraft:industrial_steel_ingot" /> (diagonal X pattern: **4×** `#c:ingots/steel`, **1×** <ItemLink id="minecraft:copper_ingot" />, **1×** <ItemLink id="minecraft:redstone" />).

<RecipeFor id="oalgocraft:industrial_steel_ingot" />

Plan on **44+** ingots to cover the full mandatory tool/armor set plus the **Industrial Age Relic**.

## Mandatory Kinetic Chain

1. **Cut Cogwheels (`a08_step_cogwheel`):** Craft **8** <ItemLink id="create:cogwheel" />. Pair small cogwheels with <ItemLink id="create:large_cogwheel" /> to step rotational speed up or down (halving/doubling RPM).
   <RecipeFor id="create:cogwheel" />
2. **Harness a Water Wheel (`a08_step_water_wheel`):** Craft **1** <ItemLink id="create:water_wheel" /> and let flowing water sweep across its outer edge. Chain several wheels together along a single <ItemLink id="create:shaft" /> — or upgrade to a <ItemLink id="create:large_water_wheel" /> for higher SU capacity!
   <RecipeFor id="create:water_wheel" />
3. **Build a Mechanical Press (`a08_research`):** Craft **1** <ItemLink id="create:mechanical_press" /> and mount it **2 blocks above a Depot or Belt**. Drop ingots underneath to stamp **Iron**, **Copper**, **Golden**, and **Brass** sheets!
   <RecipeFor id="create:mechanical_press" />
4. **Craft an Engineer's Wrench (`a08_step_press`):** Press **Golden Sheets** and assemble **1** <ItemLink id="create:wrench" />. Right-click to rotate machines/gearboxes; **Shift + Right-click** picks up any Create block instantly without breaking!
   <RecipeFor id="create:wrench" />

*(Steps `a08_step_brass` and `a08_step_coke_brick` are covered in [Chapter 3](03_gear_and_brass_foundry.md)!)*

## Optional Workshop Highlights

- **Millstone (`a08_millstone`):** Craft a <ItemLink id="create:millstone" /> to grind wheat, bones, flowers, and crushed ores early.
- **Deployer (`a08_automation`):** Mount a <ItemLink id="create:deployer" /> (uses Brass Hands!) to automate sequenced assembly — especially **Precision Mechanisms**! Rewards **2** <ItemLink id="create:precision_mechanism" />.

<ItemGrid>
  <ItemIcon id="oalgocraft:industrial_steel_ingot" />
  <ItemIcon id="create:cogwheel" />
  <ItemIcon id="create:water_wheel" />
  <ItemIcon id="create:mechanical_press" />
  <ItemIcon id="create:wrench" />
  <ItemIcon id="create:millstone" />
  <ItemIcon id="create:deployer" />
</ItemGrid>

## Next Step

Craft your Industrial Steel gear, capture a **Blaze Burner**, and alloy golden **Brass** in [Gear & Brass Foundry](03_gear_and_brass_foundry.md).
