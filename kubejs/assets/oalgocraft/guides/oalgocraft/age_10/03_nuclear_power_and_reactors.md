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
  - mekapumps:basic_electric_pump
  - mekapumps:advanced_electric_pump
  - mekapumps:elite_electric_pump
  - mekapumps:ultimate_electric_pump
  - mekanism_water_provider:water_provider
  - atmosphericwatergenerator:atmospheric_water_generator
  - atmosphericwatergenerator:air_filter
  - atmosphericwatergenerator:water_filter
  - lava_generator:lava_generator_block
  - er2create:basic_reactordisplaysource
  - er2create:reinforced_reactordisplaysource
  - er2create:basic_turbinedisplaysource
  - er2create:reinforced_turbinedisplaysource
  - er2create:energizerdisplaysource
  - remotedesk:desk
  - remotedesk:keyboard
  - remotedesk:antenna_off
  - remotedesk:usb_configurator
  - remotedesk:tablet_off
  - remotedesk:dimmer_redstone_lamp_off_15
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

## Reactor Coolant, Thermal Power & Control Rooms

Keep high-burn fission cores flooded and monitored cleanly across your base:

- **MekaPumps:** Replace rows of slow pumps with tiered high-throughput pumps — **<ItemLink id="mekapumps:basic_electric_pump" />**, **<ItemLink id="mekapumps:advanced_electric_pump" />**, **<ItemLink id="mekapumps:elite_electric_pump" />**, and **<ItemLink id="mekapumps:ultimate_electric_pump" />** — built specifically to feed hungry Mekanism Fission Reactors.
- **Mekanism Water Provider:** Place matching water or lava buckets on opposite sides of a **<ItemLink id="mekanism_water_provider:water_provider" />** to generate endless coolant fluid without consuming the buckets!
- **Atmospheric Water Generator:** Condense clean water directly from the air using an **<ItemLink id="atmosphericwatergenerator:atmospheric_water_generator" />** equipped with an **<ItemLink id="atmosphericwatergenerator:air_filter" />** and **<ItemLink id="atmosphericwatergenerator:water_filter" />** — ideal for sealed bunkers or dry dimensions.
- **Lava Generator:** Convert steady lava reserves into compact FE using the Mekanism-tier **<ItemLink id="lava_generator:lava_generator_block" />**.
- **Extreme Reactors 2 - Create Compat *(Cross-Mod Telemetry)*:** Attach **<ItemLink id="er2create:basic_reactordisplaysource" />**, **<ItemLink id="er2create:reinforced_reactordisplaysource" />**, **<ItemLink id="er2create:basic_turbinedisplaysource" />**, **<ItemLink id="er2create:reinforced_turbinedisplaysource" />**, or **<ItemLink id="er2create:energizerdisplaysource" />** blocks to show live fuel, steam, RPM, and FE statistics directly on Create Display Boards!
- **Redstone Remote Desk:** Build wireless nuclear SCRAM consoles and remote factory switchboards with a **<ItemLink id="remotedesk:desk" />**, **<ItemLink id="remotedesk:keyboard" />**, **<ItemLink id="remotedesk:antenna_off" />**, **<ItemLink id="remotedesk:usb_configurator" />**, portable **<ItemLink id="remotedesk:tablet_off" />**, and indicator **<ItemLink id="remotedesk:dimmer_redstone_lamp_off_15" />** blocks.

<ItemGrid>
  <ItemIcon id="mekapumps:ultimate_electric_pump" />
  <ItemIcon id="mekanism_water_provider:water_provider" />
  <ItemIcon id="atmosphericwatergenerator:atmospheric_water_generator" />
  <ItemIcon id="lava_generator:lava_generator_block" />
  <ItemIcon id="er2create:reinforced_reactordisplaysource" />
  <ItemIcon id="remotedesk:desk" />
  <ItemIcon id="remotedesk:antenna_off" />
</ItemGrid>

## High-Thrust Airship & Jet Propulsion *(Optional)*

- **Create Aeronautics: Mekanism Compatibility *(Cross-Mod Bridge)*:** Mount working Mekanism machines, transmitters, fluid/chemical tanks, and teleporters directly aboard moving **Create: Aeronautics** physics airships!

- **Create: Simulated Thrusters:** Strap a **<ItemLink id="create_simulated_thrusters:blaze_thruster" />** onto heavy physics vessels for main thrust and balance maneuvering with **<ItemLink id="create_simulated_thrusters:redstone_thruster" />** units.
- **More Propulsion:** Assemble multi-stage jet turbines starting from a **<ItemLink id="morepropulsion:compressor" />** and bolt on an **<ItemLink id="morepropulsion:afterburner" />** for high-speed bursts!
