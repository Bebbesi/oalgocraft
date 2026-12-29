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
  - nuclearcraftneohaul:manufactory
  - nuclearcraftneohaul:separator
  - nuclearcraftneohaul:decay_hastener
  - nuclearcraftneohaul:fuel_reprocessor
  - nuclearcraftneohaul:alloy_furnace
  - nuclearcraftneohaul:fluid_infuser
  - nuclearcraftneohaul:melter
  - nuclearcraftneohaul:supercooler
  - nuclearcraftneohaul:crystallizer
  - nuclearcraftneohaul:solid_fuel_fission_controller
  - nuclearcraftneohaul:molten_salt_fission_controller
  - nuclearcraftneohaul:pebble_bed_fission_controller
  - nuclearcraftneohaul:fission_reactor_casing
  - nuclearcraftneohaul:fission_fuel_cell
  - nuclearcraftneohaul:fission_fuel_vessel
  - nuclearcraftneohaul:heat_exchanger_controller
  - nuclearcraftneohaul:condenser_controller
  - nuclearcraftneohaul:turbine_controller
  - nuclearcraftneohaul:rtg_uranium
  - nuclearcraftneohaul:rtg_plutonium
  - nuclearcraftneohaul:rtg_americium
  - nuclearcraftneohaul:rtg_californium
  - nuclearcraftneohaul:geiger_counter
  - nuclearcraftneohaul:geiger_counter_block
  - nuclearcraftneohaul:hazmat_helmet
  - nuclearcraftneohaul:hazmat_chestplate
  - nuclearcraftneohaul:hazmat_leggings
  - nuclearcraftneohaul:hazmat_boots
  - nuclearcraftneohaul:radaway
  - nuclearcraftneohaul:rad_x
  - nuclearcraftneohaul:radiation_scrubber
  - nuclearcraftneohaul:radiation_badge
  - nuclearcraftneohaul:heavy_radiation_shielding
  - nuclearcraftneohaul:wasteland_portal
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

## NuclearCraft: Neohaul — Processors, Fission, Turbines & Wasteland

**Age 10** unlocks the complete **NuclearCraft: Neohaul** nuclear engineering suite — from precision isotope chemistry and multi-architecture fission cores to steam turbines, passive RTGs, radiation management, and the **Nuclear Wasteland** dimension. *(NuclearCraft's Quantum Computer and ComputerCraft telemetry ports unlock next in Age 11.)*

### Processing & Isotope Chemistry

- **Core Solids & Isotopes:** Crush ores and compounds in the **<ItemLink id="nuclearcraftneohaul:manufactory" />**, smelt high-grade alloys in the **<ItemLink id="nuclearcraftneohaul:alloy_furnace" />**, split isotopes in the **<ItemLink id="nuclearcraftneohaul:separator" />**, accelerate radioactive decay in the **<ItemLink id="nuclearcraftneohaul:decay_hastener" />**, and recover fissile actinides from spent fuel inside the **<ItemLink id="nuclearcraftneohaul:fuel_reprocessor" />**.
- **Fluids & Cryogenics:** Enrich materials in the **<ItemLink id="nuclearcraftneohaul:fluid_infuser" />**, liquefy salts and alloys in the **<ItemLink id="nuclearcraftneohaul:melter" />**, chill coolants in the **<ItemLink id="nuclearcraftneohaul:supercooler" />**, and precipitate pure crystals in the **<ItemLink id="nuclearcraftneohaul:crystallizer" />** — scale throughput cleanly with **<ItemLink id="nuclearcraftneohaul:speed_upgrade" />** and **<ItemLink id="nuclearcraftneohaul:energy_upgrade" />** modules.

### Multi-Architecture Fission Reactors

- **Three Reactor Architectures:** Frame a hollow multiblock with **<ItemLink id="nuclearcraftneohaul:fission_reactor_casing" />** and **<ItemLink id="nuclearcraftneohaul:fission_glass" />**, then choose a controller: **<ItemLink id="nuclearcraftneohaul:solid_fuel_fission_controller" />** (using **<ItemLink id="nuclearcraftneohaul:fission_fuel_cell" />** clusters), **<ItemLink id="nuclearcraftneohaul:molten_salt_fission_controller" />** (using **<ItemLink id="nuclearcraftneohaul:fission_fuel_vessel" />** loops), or **<ItemLink id="nuclearcraftneohaul:pebble_bed_fission_controller" />** (using **<ItemLink id="nuclearcraftneohaul:fission_fuel_chamber" />** beds).
- **Thermal Balance:** Place valid heat sinks, coolant heaters, and neutron moderators according to adjacency rules so cooling matches or exceeds heat generation — overheating melts the core into hazardous corium!

### Heat Exchangers, Condensers & Steam Turbines

- **Closed-Loop Thermal Power:** Pipe hot fission coolant into a **<ItemLink id="nuclearcraftneohaul:heat_exchanger_controller" />** (<ItemLink id="nuclearcraftneohaul:heat_exchanger_casing" /> + <ItemLink id="nuclearcraftneohaul:copper_heat_exchanger_tube" />) to boil pressurized steam, drive a multiblock **<ItemLink id="nuclearcraftneohaul:turbine_controller" />** (<ItemLink id="nuclearcraftneohaul:turbine_casing" />, <ItemLink id="nuclearcraftneohaul:turbine_rotor_shaft" />, and <ItemLink id="nuclearcraftneohaul:steel_turbine_rotor_blade" /> with dynamo coils) for massive FE output, and condense exhaust steam back into reusable coolant inside a **<ItemLink id="nuclearcraftneohaul:condenser_controller" />**.

### Passive RTGs & Decay Power

- **Zero-Maintenance Generators:** Place Radioisotope Thermoelectric Generators — **<ItemLink id="nuclearcraftneohaul:rtg_uranium" />**, **<ItemLink id="nuclearcraftneohaul:rtg_plutonium" />**, **<ItemLink id="nuclearcraftneohaul:rtg_americium" />**, and **<ItemLink id="nuclearcraftneohaul:rtg_californium" />** — for continuous, fuel-free FE power anywhere in your base, or surround a **<ItemLink id="nuclearcraftneohaul:decay_generator" />** with radioactive blocks.

### Radiation Safety & The Nuclear Wasteland

- **Detection, Protection & Cleanup:** Monitor personal and chunk radiation with a **<ItemLink id="nuclearcraftneohaul:geiger_counter" />**, stationary **<ItemLink id="nuclearcraftneohaul:geiger_counter_block" />**, or **<ItemLink id="nuclearcraftneohaul:radiation_badge" />**. Suit up in full NuclearCraft Hazmat gear (**<ItemLink id="nuclearcraftneohaul:hazmat_helmet" />**, **<ItemLink id="nuclearcraftneohaul:hazmat_chestplate" />**, **<ItemLink id="nuclearcraftneohaul:hazmat_leggings" />**, and **<ItemLink id="nuclearcraftneohaul:hazmat_boots" />**) or combine **<ItemLink id="nuclearcraftneohaul:heavy_radiation_shielding" />** onto existing armor, counter exposure with **<ItemLink id="nuclearcraftneohaul:radaway" />** and **<ItemLink id="nuclearcraftneohaul:rad_x" />**, and purify contaminated chunks with a **<ItemLink id="nuclearcraftneohaul:radiation_scrubber" />**.
- **Nuclear Wasteland Dimension:** Place and enter a **<ItemLink id="nuclearcraftneohaul:wasteland_portal" />** to reach the irradiated **Nuclear Wasteland** — home to scarred **<ItemLink id="nuclearcraftneohaul:wasteland_earth" />**, **<ItemLink id="nuclearcraftneohaul:glowing_mushroom" />** groves, **<ItemLink id="nuclearcraftneohaul:solidified_corium" />** deposits, and hostile Feral Ghouls. Never step through without full Hazmat shielding, a Geiger Counter, and spare RadAway!

<ItemGrid>
  <ItemIcon id="nuclearcraftneohaul:manufactory" />
  <ItemIcon id="nuclearcraftneohaul:solid_fuel_fission_controller" />
  <ItemIcon id="nuclearcraftneohaul:heat_exchanger_controller" />
  <ItemIcon id="nuclearcraftneohaul:condenser_controller" />
  <ItemIcon id="nuclearcraftneohaul:turbine_controller" />
  <ItemIcon id="nuclearcraftneohaul:rtg_californium" />
  <ItemIcon id="nuclearcraftneohaul:geiger_counter" />
  <ItemIcon id="nuclearcraftneohaul:wasteland_portal" />
</ItemGrid>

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
