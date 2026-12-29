---
navigation:
  title: 4b. Dyson Sphere Program
  parent: index.md
  position: 45
  icon: dysoncubeproject:em_railejector_controller
item_ids:
  - dysoncubeproject:multiblock_structure
  - dysoncubeproject:em_railejector_controller
  - dysoncubeproject:ray_receiver_controller
  - dysoncubeproject:solar_sail
  - dysoncubeproject:solar_sail_package
  - dysoncubeproject:beam
  - dysoncubeproject:beam_package
  - ccdysoncube:dyson_data_connector
---

# 4b. Dyson Cube Project & ComputerCraft Telemetry

Why rely on terrestrial generators when you can harvest the star itself? **Age 12** unlocks **Dyson Cube Project** and its **CC: Dyson Cube Program** peripheral bridge so you can assemble an orbital Dyson Swarm and beam limitless cosmic power back to your base!

## Building the Dyson Swarm

1. **Assemble an EM Rail Ejector:** Craft an **<ItemLink id="dysoncubeproject:em_railejector_controller" />** alongside **<ItemLink id="dysoncubeproject:multiblock_structure" />** blocks on an open surface with clear sky access and feed steady FE power.
2. **Launch Solar Sails & Beams:** Automate **<ItemLink id="dysoncubeproject:solar_sail" />** (or compacted **<ItemLink id="dysoncubeproject:solar_sail_package" />**) and structural **<ItemLink id="dysoncubeproject:beam" />** (**<ItemLink id="dysoncubeproject:beam_package" />**) production via your AE2 network, then feed them into your EM Rail Ejector to launch them into solar orbit!
3. **Harvest Power with a Ray Receiver:** Build a **<ItemLink id="dysoncubeproject:ray_receiver_controller" />** multiblock pointing at the sky to capture continuous beamed stellar energy directly as massive FE output — zero fuel consumption and zero radiation risk!

<ItemGrid>
  <ItemIcon id="dysoncubeproject:multiblock_structure" />
  <ItemIcon id="dysoncubeproject:em_railejector_controller" />
  <ItemIcon id="dysoncubeproject:solar_sail" />
  <ItemIcon id="dysoncubeproject:beam" />
  <ItemIcon id="dysoncubeproject:ray_receiver_controller" />
  <ItemIcon id="ccdysoncube:dyson_data_connector" />
</ItemGrid>

## CC: Dyson Cube Program — Lua Monitoring & Launch Control

Place a **<ItemLink id="ccdysoncube:dyson_data_connector" />** directly beside a **CC:Tweaked** computer (or connect it over a Wired Modem network) to expose live Dyson Sphere statistics to Lua scripts:

- Read live orbital sail counts, total star-harvested capacity, and receiver draw on wall-sized **ComputerCraft Monitors**.
- Automatically throttle EM Rail Ejector feeding once your Dyson Swarm hits your target megawatt output, saving sails and AE2 crafting bandwidth!
