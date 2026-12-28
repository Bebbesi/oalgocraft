---
navigation:
  title: 3. Reactors & Radiation Safety
  parent: index.md
  position: 30
  icon: mekanismgenerators:fission_reactor_port
item_ids:
  - mekanismgenerators:fission_reactor_port
  - mekanismgenerators:fission_reactor_casing
  - mekanismgenerators:turbine_casing
  - mekanism:hazmat_mask
  - mekanism:hazmat_gown
  - mekanism:hazmat_pants
  - mekanism:hazmat_boots
  - mekanism:radioactive_waste_barrel
  - bigreactors:basic_reactorcontroller
  - createnuclear:reactor_controller
---

# 3. Reactors & Radiation Safety

## Optional Milestone — Build a fission reactor port

Unlocked after **Print control circuits** and **Make 2 steel casings**. Combine 4 lead ingots and 1 Steel Casing for Fission Reactor Casings, then surround 1 Elite Control Circuit with 4 casings to craft **<ItemLink id="mekanismgenerators:fission_reactor_port" />** (yields 2 ports; rewards **2x <ItemLink id="minecraft:ender_eye" />** + **185 XP**). Build your reactor **far from your main storage room** (or inside a dedicated bunker chunk-loaded separately!).

<ItemGrid>
  <ItemIcon id="mekanismgenerators:fission_reactor_casing" />
  <ItemIcon id="mekanismgenerators:fission_reactor_port" />
  <ItemIcon id="mekanismgenerators:fission_fuel_assembly" />
  <ItemIcon id="mekanismgenerators:control_rod_assembly" />
  <ItemIcon id="mekanismgenerators:turbine_casing" />
  <ItemIcon id="mekanismgenerators:turbine_rotor" />
  <ItemIcon id="mekanism:radioactive_waste_barrel" />
</ItemGrid>

### Essential Safety Checklist

- **Wear full Hazmat Gear** whenever handling radioactive gases or nuclear waste: <ItemLink id="mekanism:hazmat_mask" />, <ItemLink id="mekanism:hazmat_gown" />, <ItemLink id="mekanism:hazmat_pants" />, and <ItemLink id="mekanism:hazmat_boots" />.
- *(Optional)* **Assemble a Geiger Counter:** Craft a <ItemLink id="mekanism:geiger_counter" /> (rewards a Hazmat Mask) to check radiation levels before opening pressurized pipes.
- **Never break pipes containing nuclear waste!** Pipe waste cleanly via <ItemLink id="mekanism:basic_pressurized_tube" /> into <ItemLink id="mekanism:radioactive_waste_barrel" /> blocks to decay safely, or reprocess into <ItemLink id="mekanism:pellet_plutonium" /> and <ItemLink id="mekanism:pellet_polonium" />.
- **Coolant loop first:** Pair the Fission Reactor with an **Industrial Turbine** (<ItemLink id="mekanismgenerators:turbine_casing" /> + <ItemLink id="mekanismgenerators:turbine_rotor" />) and redundant water pumps so steam turns into massive FE and cooled water loops back into the core.
- **Redstone kill-switch:** Always wire logic ports to shut down control rods automatically if core damage exceeds **1%** or coolant drops low.

## Alternative Reactor Mods Unlocked at Age 10

- **Extreme Reactors — Build a Basic Reactor Controller *(optional)*:** No meltdown explosions! Build a simple starter core from <ItemLink id="bigreactors:basic_reactorcasing" />, <ItemLink id="bigreactors:basic_reactorcontroller" />, <ItemLink id="bigreactors:basic_reactorfuelrod" />, <ItemLink id="bigreactors:basic_reactorcontrolrod" />, and <ItemLink id="bigreactors:basic_reactorpowertapfe_active" /> fueled with <ItemLink id="bigreactors:yellorium_ingot" /> (outputs <ItemLink id="bigreactors:cyanite_ingot" />).
- **Create Nuclear — Cast Create Nuclear Casings *(optional)*:** Kinetic-meets-atomic reactors using <ItemLink id="createnuclear:reactor_casing" /> (rewards **4×** Yellowcake), <ItemLink id="createnuclear:reactor_controller" />, and <ItemLink id="createnuclear:uranium_rod" />.
- **Create: Atomic *(optional)*:** Build kinetic steam-turbine reactors from **<ItemLink id="createatomic:reactor_casing" />** and **<ItemLink id="createatomic:refined_uranium_rod" />** assemblies — always wear radiation gear like the **<ItemLink id="createatomic:hazmat_helmet" />** near live cores.
- **Cleaner alternatives:** Scale early power with <ItemLink id="mekanismgenerators:gas_burning_generator" /> (ethylene!) before jumping to fission, or aim late-game toward <ItemLink id="mekanismgenerators:fusion_reactor_controller" />.

## High-Thrust Airship & Jet Propulsion *(Optional)*

- **Create: Simulated Thrusters:** Strap a **<ItemLink id="create_simulated_thrusters:blaze_thruster" />** onto heavy physics vessels for main thrust and balance maneuvering with **<ItemLink id="create_simulated_thrusters:redstone_thruster" />** units.
- **More Propulsion:** Assemble multi-stage jet turbines starting from a **<ItemLink id="morepropulsion:compressor" />** and bolt on an **<ItemLink id="morepropulsion:afterburner" />** for high-speed bursts!
